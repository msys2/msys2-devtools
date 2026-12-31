import os
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path
from tempfile import TemporaryDirectory

from .utils import get_temp_dir_for_root


MSYS_PATHS = ("msys/x86_64", "msys/i686", "msys/aarch64")
# Repository selector -> (relative directory, database name)
REPOSITORIES = {
    **{path: (path, "msys") for path in MSYS_PATHS},
    **{
        repo: (f"mingw/{repo}", repo)
        for repo in ("mingw32", "mingw64", "ucrt64", "clang64", "clang32", "clangarm64", "mingwarm64")
    },
}


def ensure_signature(archive: Path, key: str) -> None:
    signature = Path(f"{archive}.sig")
    if signature.is_symlink() or (signature.exists() and not signature.is_file()):
        raise ValueError(f"Expected a regular signature file: {signature}")
    if signature.exists():
        verify_signature(archive)
        return

    # GPG can leave a partial file behind if interrupted.
    with TemporaryDirectory(dir=archive.parent) as temp:
        pending = Path(temp) / signature.name
        subprocess.run(
            ["gpg", "--detach-sign", "--local-user", key, "--output", str(pending), str(archive)], check=True
        )
        verify_signature(archive, pending)
        pending.replace(signature)


def test_signing(root: Path, key: str) -> None:
    key_id = key if key.lower().startswith("0x") else f"0x{key}"
    subprocess.run(["gpg", "--recv-keys", key_id], check=True)
    with TemporaryDirectory(dir=get_temp_dir_for_root(root)) as temp:
        probe = Path(temp) / "signing-test"
        probe.write_bytes(b"MSYS2 repository signing test\n")
        ensure_signature(probe, key)


def verify_zstd_archive(archive: Path) -> None:
    subprocess.run(["zstd", "--quiet", "--test", str(archive)], check=True)


def verify_signature(archive: Path, signature: Path | None = None) -> None:
    subprocess.run(["gpg", "--verify", str(signature or f"{archive}.sig"), str(archive)], check=True)


def publish_archives(destination: Path, archives: Sequence[Path]) -> None:
    """Publish complete files while retaining the staged originals for retries."""
    with TemporaryDirectory(dir=get_temp_dir_for_root(destination)) as temp:
        for archive in archives:
            for path in (archive, Path(f"{archive}.sig")):
                pending = Path(temp) / path.name
                shutil.copy2(path, pending)
                pending.replace(destination / path.name)


def clear_staged_archives(archives: Sequence[Path]) -> None:
    for archive in archives:
        # If interrupted, the remaining archive can be rediscovered and signed.
        Path(f"{archive}.sig").unlink()
        archive.unlink()


def update_database(
    destination: Path, dbname: str, key: str, *, add: Sequence[Path] = (), remove: Sequence[str] = ()
) -> None:
    """Verify the update before publishing packages, followed by the database."""
    if bool(add) == bool(remove):
        raise ValueError("Specify packages to either add or remove")
    command = ["repo-add", "-n", "-p"] if add else ["repo-remove"]
    packages = [str(path) for path in add] if add else remove
    archives = [f"{dbname}.db.tar.zst", f"{dbname}.files.tar.zst"]
    archive_files = [*archives, *(f"{name}.sig" for name in archives)]
    with TemporaryDirectory(prefix=".msys2-repo-", dir=get_temp_dir_for_root(destination)) as temp:
        directory = Path(temp)
        for name in archive_files:
            shutil.copy2(destination / name, directory / name)

        scratch = directory / "scratch"
        scratch.mkdir()
        env = {
            **os.environ,
            "GPGKEY": key,
            "TMPDIR": str(scratch),
            "ZSTD_CLEVEL": "19",
            "ZSTD_NBTHREADS": str(os.cpu_count() or 1),
        }
        subprocess.run([*command, "-s", "-v", str(directory / archives[0]), *packages], check=True, env=env)
        for name in archives:
            verify_zstd_archive(directory / name)
            verify_signature(directory / name)

        # Both repo commands regenerate the short names from the archives.
        aliases = []
        for target in archive_files:
            alias = directory / target.replace(".tar.zst", "")
            if not alias.is_file() or (alias.is_symlink() and alias.readlink() != Path(target)):
                raise ValueError(f"{command[0]} did not produce a usable {alias.name}")
            aliases.append(alias.name)

        if add:
            publish_archives(destination, add)
        for name in (*archive_files, *aliases):
            (directory / name).replace(destination / name)
        clear_staged_archives(add)
