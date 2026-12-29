import argparse
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import requests

from msys2_devtools.utils import get_gpg_key, get_temp_dir_for_root, require_repo_root, write_lastupdate


REPO_PATHS = {
    "msys": "msys/x86_64",
    **{
        repo: f"mingw/{repo}"
        for repo in ("mingw32", "mingw64", "ucrt64", "clang64", "clang32", "clangarm64", "mingwarm64")
    },
}
REMOVALS_URL = "https://packages.msys2.org/api/removals"


def fetch_pending_removals() -> dict[str, list[str]]:
    response = requests.get(REMOVALS_URL, params={"recursive": "true"}, timeout=30)
    response.raise_for_status()
    entries = response.json()
    if not isinstance(entries, list):
        raise ValueError("Expected a list of pending removals")

    grouped: dict[str, list[str]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Expected each pending removal to be an object")
        repo = entry.get("repo")
        if not isinstance(repo, str) or repo not in REPO_PATHS:
            raise ValueError(f"Unknown repository in pending removals: {repo!r}")
        grouped.setdefault(repo, []).append(entry["name"])
    return {repo: list(dict.fromkeys(names)) for repo, names in grouped.items()}


def test_signing(root: Path, key: str) -> None:
    key_id = key if key.lower().startswith("0x") else f"0x{key}"
    subprocess.run(["gpg", "--recv-keys", key_id], check=True)

    with TemporaryDirectory(dir=get_temp_dir_for_root(root)) as temp:
        probe = Path(temp) / "signing-test"
        probe.write_bytes(b"MSYS2 repository signing test\n")
        subprocess.run(["gpg", "--detach-sign", "--local-user", key, str(probe)], check=True)


def verify_zstd_archive(archive: Path) -> None:
    subprocess.run(["zstd", "--quiet", "--test", str(archive)], check=True)


def verify_signature(archive: Path) -> None:
    subprocess.run(["gpg", "--verify", f"{archive}.sig", str(archive)], check=True)


def remove_database_entries(database: Path, packages: list[str], key: str) -> None:
    with TemporaryDirectory(prefix="repo-remove-scratch-", dir=get_temp_dir_for_root(database.parent)) as scratch:
        env = {
            **os.environ,
            "GPGKEY": key,
            "TMPDIR": scratch,
            "ZSTD_CLEVEL": "19",
            "ZSTD_NBTHREADS": str(os.cpu_count() or 1),
        }
        subprocess.run(["repo-remove", "-s", "-v", str(database), *packages], check=True, env=env)


def remove_packages(root: Path, repo: str, packages: list[str]) -> None:
    if repo not in REPO_PATHS:
        raise ValueError(f"Unknown repository: {repo!r}")
    packages = list(dict.fromkeys(packages))
    if not packages:
        raise ValueError("Specify at least one package to remove")

    destination = root / REPO_PATHS[repo]
    key = get_gpg_key()
    with TemporaryDirectory(prefix=".msys2-repo-remove-", dir=get_temp_dir_for_root(root)) as temp:
        directory = Path(temp)

        database_archive = f"{repo}.db.tar.zst"
        archives = [database_archive, f"{repo}.files.tar.zst"]
        aliases = [name.removesuffix(".tar.zst") for name in archives]
        archive_files = [*archives, *(f"{name}.sig" for name in archives)]
        alias_files = [*aliases, *(f"{name}.sig" for name in aliases)]
        print(f"==> {REPO_PATHS[repo]}", flush=True)
        # repo-remove regenerates the short names from the archives.
        for name in archive_files:
            shutil.copy2(destination / name, directory / name)
        test_signing(root, key)
        remove_database_entries(directory / database_archive, packages, key)
        for name in archives:
            verify_zstd_archive(directory / name)
            verify_signature(directory / name)
        for name, target in zip(alias_files, archive_files):
            alias = directory / name
            if not alias.is_file() or (alias.is_symlink() and alias.readlink() != Path(target)):
                raise ValueError(f"repo-remove did not produce a usable {name}")

        for name in (*archive_files, *alias_files):
            (directory / name).replace(destination / name)
        write_lastupdate(root)


def main() -> None:
    parser = argparse.ArgumentParser(description="Remove packages from a repository database", allow_abbrev=False)
    parser.add_argument("repo", choices=REPO_PATHS)
    parser.add_argument("packages", nargs="+", metavar="PACKAGE")
    args = parser.parse_args()
    remove_packages(require_repo_root(), args.repo, args.packages)


def pending_main() -> None:
    parser = argparse.ArgumentParser(description="Review and apply pending package removals", allow_abbrev=False)
    parser.parse_args()
    grouped = fetch_pending_removals()
    if not grouped:
        print("No pending removals.")
        return
    root = require_repo_root()
    for repo, names in grouped.items():
        for name in names:
            print(f"Removing '{name}' from '{repo}'")
    try:
        answer = input("OK to remove? [y/N] ")
    except EOFError:
        answer = ""
    if answer.strip().upper() != "Y":
        print("Aborting")
        return
    for repo, names in grouped.items():
        remove_packages(root, repo, names)
