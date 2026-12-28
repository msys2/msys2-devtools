import os
import sys
import fnmatch
import argparse
from datetime import datetime, timedelta

from msys2_devtools.exttarfile import tarfile
from msys2_devtools.utils import get_repo_root


def get_db_references(db_path):
    """Return the binary filenames and source base/version keys referenced by the DB."""

    binary_names = set()
    source_keys = set()

    with tarfile.TarFile.open(db_path, mode='r') as tar:
        for info in tar.getmembers():
            file_name = info.name.rsplit("/", 1)[-1]
            if file_name == "desc":
                infofile = tar.extractfile(info)
                if infofile is None:
                    raise ValueError(f"{db_path}: {info.name} is not a readable file")
                with infofile:
                    infodata = infofile.read().decode()
                lines = infodata.splitlines()

                def get_value(key, default=None):
                    if key in lines:
                        return lines[lines.index(key) + 1]
                    assert default is not None
                    return default

                filename = get_value("%FILENAME%")
                assert fnmatch.fnmatchcase(filename, "*.pkg.*")
                source_base = get_value("%BASE%", get_value("%NAME%"))
                version = get_value("%VERSION%")
                binary_names.add(filename)
                source_keys.add(f"{source_base}-{version}")

    return binary_names, source_keys


def log(*message):
    """Print to stderr, so we can redirect stdout for the file list"""

    print('\033[94m' + "[LOG]" + '\033[0m', end=" ", file=sys.stderr)
    print(*message, file=sys.stderr)


def find_dbs(target_dir):
    """Recursively look for DB files"""

    db_paths = set()
    target_dir = os.path.realpath(target_dir)
    for root, dirs, files in os.walk(target_dir):
        for name in files:
            if fnmatch.fnmatch(name, '*.db'):
                db_paths.add(os.path.join(root, name))

    return db_paths


def get_dirs_to_prune(db_path, target_dir):
    """Include shared sources only when scanning the parent of the repo."""

    dir_ = os.path.dirname(db_path)
    if os.path.samefile(dir_, target_dir):
        return {dir_}

    sources = os.path.normpath(os.path.join(dir_, '..', 'sources'))
    assert os.path.exists(dir_)
    assert os.path.exists(sources)
    return {dir_, sources}


def is_protected(entry, binary_names, source_keys):
    """Check whether an entry is repo metadata or referenced by a DB."""

    if entry.endswith((".db", ".files")) or ".db." in entry or ".files." in entry:
        return True

    if entry.removesuffix(".sig") in binary_names:
        return True

    source_key, marker, _ = entry.rpartition(".src.")
    return bool(marker) and source_key in source_keys


def get_files_to_prune(target_dir, time_delta):
    """Gives a list of paths to delete"""

    newest_mtime = 0.0
    prune_mapping = {}
    for db_path in find_dbs(target_dir):
        log("Found DB:", db_path)
        db_mtime = os.path.getmtime(db_path)
        if db_mtime > newest_mtime:
            newest_mtime = db_mtime

        binary_names, source_keys = get_db_references(db_path)
        for prune_dir in get_dirs_to_prune(db_path, target_dir):
            if prune_dir not in prune_mapping:
                log("Found prune location:", prune_dir)
                prune_mapping[prune_dir] = (set(), set())
            protected_binaries, protected_sources = prune_mapping[prune_dir]
            protected_binaries.update(binary_names)
            protected_sources.update(source_keys)

    log("Searching...")
    ref_mtime = datetime.fromtimestamp(newest_mtime)
    paths_to_delete = set()
    for prune_dir, (binary_names, source_keys) in sorted(prune_mapping.items()):
        log("Dir:", prune_dir)

        def group_by_package_name_and_ext(entries):
            groups = {}
            for e in entries:
                name = e.rsplit("-", 3)[0]
                ext = e.rsplit("-", 1)[-1].split(".", 1)[-1]
                # normalize different compression types
                ext = ext.replace(".xz", "").replace(".zst", "").replace(".gz", "")
                if ext.startswith("src."):
                    name = e.rsplit("-", 2)[0]
                else:
                    name = e.rsplit("-", 3)[0]
                groups.setdefault((name, ext), []).append(e)
            return list(groups.values())

        def get_timestamp(entry):
            path = os.path.join(prune_dir, entry)
            return datetime.fromtimestamp(os.path.getmtime(path))

        def is_too_old(dt, factor=1):
            return dt <= ref_mtime and ref_mtime - dt > time_delta * factor

        def group_get_paths_too_old(group, not_to_delete):
            # For every group we keep one package that is older than the cut-off point
            # so that at the cut-off point all packages of the DB synced at the time still exist
            timestamps = {entry: get_timestamp(entry) for entry in group}
            group.sort(key=timestamps.__getitem__)
            maybe_too_old = set()
            for i, e in enumerate(group):
                if not is_too_old(timestamps[e]):
                    maybe_too_old.update(group[:max(0, i-1)])
                    break
            else:
                # XXX: In case a package got removed from the DB and all are too old we might still
                # want to keep the last one since it might have been in the DB back then.
                # We can't be sure though, so just keek it if it's not older than 4 * time_delta
                if is_too_old(timestamps[group[-1]], 4):
                    maybe_too_old.update(group)
                else:
                    maybe_too_old.update(group[:-1])
            return [os.path.join(prune_dir, e) for e in maybe_too_old if e not in not_to_delete]

        # we group package by type and name and keep only one package per group around
        # that is older than the prune date
        entries = sorted(os.listdir(prune_dir))
        not_to_delete = {entry for entry in entries if is_protected(entry, binary_names, source_keys)}

        for group in group_by_package_name_and_ext(entries):
            paths_to_delete.update(group_get_paths_too_old(group, not_to_delete))

    def get_related_files(path: str) -> list[str]:
        """Returns a list of related files which should be deleted together with the given file"""

        if not path.endswith(".sig"):
            return [path + ".sig"]
        else:
            return [path[:-4]]

    def related_also_to_delete(path: str) -> bool:
        """Returns True if all related files are also to be deleted, or don't exist"""

        for related in get_related_files(path):
            if related not in paths_to_delete and os.path.exists(related):
                return False
        return True

    paths_to_delete = set(p for p in paths_to_delete if related_also_to_delete(p))

    return paths_to_delete


def main():
    parser = argparse.ArgumentParser(
        description="List old packages to prune", allow_abbrev=False)
    parser.add_argument(
        "root", nargs="?",
        help="repository directory, or a parent directory to also prune shared sources (default: MSYS2_REPO_ROOT)",
    )
    parser.add_argument("--days", default=365 * 1.75, type=int,
                        help="days after which a package can be pruned")

    args = parser.parse_args()
    root = args.root
    if root is None:
        root = get_repo_root()
        if root is None:
            parser.error("specify root or set MSYS2_REPO_ROOT")

    log(f"Pruning unused files older than {args.days} days")
    time_delta = timedelta(days=args.days)
    paths = get_files_to_prune(root, time_delta)
    log(f"Found {len(paths)} files to prune")

    size = 0
    for path in sorted(paths):
        size += os.path.getsize(path)
        log(str(datetime.fromtimestamp(os.path.getmtime(path))).split()[0], path)
    log(f"Removing would save {size / 1024 ** 3: .3f} GB")

    choice = input("OK to delete? [Y/n] ")
    if choice.upper() != "Y":
        print("Aborting")
        return

    for path in sorted(paths):
        log(f"Removing {path}")
        os.remove(path)
