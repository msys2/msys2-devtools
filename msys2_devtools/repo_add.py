import argparse
from pathlib import Path

from .repo_common import (
    REPOSITORIES,
    clear_staged_archives,
    ensure_signature,
    publish_archives,
    test_signing,
    update_database,
    verify_zstd_archive,
)
from .utils import get_gpg_key, require_repo_root, write_lastupdate


def add_packages(root: Path, staging: Path) -> None:
    if not staging.is_absolute() or not staging.is_dir() or staging.samefile(root):
        raise ValueError("Staging must be an absolute directory separate from the published repository")

    sources = {
        path: sorted((staging / path).glob("*.src.tar.zst")) for path in ("mingw/sources", "msys/sources")
    }
    packages = {
        (path, dbname): sorted((staging / path).glob("*.pkg.tar.zst"))
        for path, dbname in REPOSITORIES.values()
    }
    archives = [archive for group in (*sources.values(), *packages.values()) for archive in group]
    if not archives:
        return

    key = get_gpg_key()
    test_signing(root, key)
    for archive in archives:
        print(archive, flush=True)
        if archive.is_symlink() or not archive.is_file():
            raise ValueError(f"Expected a regular archive: {archive}")
        verify_zstd_archive(archive)
        ensure_signature(archive, key)

    for (path, dbname), files in packages.items():
        if files:
            print(f"==> {path}", flush=True)
            update_database(root / path, dbname, key, add=files)
    for path, files in sources.items():
        if files:
            print(f"==> {path}", flush=True)
            publish_archives(root / path, files)
            clear_staged_archives(files)
    write_lastupdate(root)


def main() -> None:
    parser = argparse.ArgumentParser(description="Publish staged packages and sources", allow_abbrev=False)
    parser.add_argument("staging", type=Path, help="Staging directory")
    args = parser.parse_args()
    add_packages(require_repo_root(), args.staging.absolute())
