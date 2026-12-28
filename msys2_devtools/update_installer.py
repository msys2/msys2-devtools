import argparse
import hashlib
import re
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import requests
from github import Github

from msys2_devtools.utils import get_repo_root


REPOSITORY = "msys2/msys2-installer"
RELEASE_TAG = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
INSTALLER_FILES = {
    "msys2-base-x86_64-{version}.tar.xz": "msys2-x86_64-latest.tar.xz",
    "msys2-base-x86_64-{version}.tar.zst": "msys2-x86_64-latest.tar.zst",
    "msys2-x86_64-{version}.exe": "msys2-x86_64-latest.exe",
    "msys2-base-x86_64-{version}.sfx.exe": "msys2-x86_64-latest.sfx.exe",
}


def select_release(repo, tag):
    if tag:
        return repo.get_release(tag)

    latest = None
    for release in repo.get_releases():
        if release.draft or release.prerelease:
            continue
        if not RELEASE_TAG.fullmatch(release.tag_name):
            continue
        if latest is None or release.tag_name > latest.tag_name:
            latest = release

    if latest is None:
        raise ValueError(f"No stable installer release found in {REPOSITORY}")
    return latest


def installer_assets(release):
    assets = {asset.name: asset for asset in release.get_assets()}
    version = release.tag_name.replace("-", "")
    for template, link in INSTALLER_FILES.items():
        filename = template.format(version=version)
        for suffix in ("", ".sig"):
            name = filename + suffix
            asset = assets.get(name)
            if asset is None:
                raise ValueError(f"Release asset is missing: {name}")
            if not re.fullmatch(r"sha256:[0-9a-f]{64}", asset.digest or ""):
                raise ValueError(f"Release asset has no valid SHA-256 digest: {name}")
            yield asset, link + suffix


def download(asset, destination):
    sha256 = hashlib.sha256()
    with requests.get(asset.browser_download_url, stream=True, timeout=60) as response:
        response.raise_for_status()
        with destination.open("wb") as output:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                output.write(chunk)
                sha256.update(chunk)
    if f"sha256:{sha256.hexdigest()}" != asset.digest:
        raise ValueError(f"SHA-256 mismatch for {asset.name}")


def write_lastupdate(root):
    (root / "lastupdate").write_text(f"{int(time.time())}\n", encoding="ascii")


def publish(root, assets):
    distrib = root / "distrib"
    destination = distrib / "x86_64"
    with TemporaryDirectory(dir=destination) as files, TemporaryDirectory(dir=distrib) as links:
        files, links = Path(files), Path(links)
        for asset, link in assets:
            print(f"Downloading {asset.name}", flush=True)
            download(asset, files / asset.name)
            (links / link).symlink_to(Path("x86_64") / asset.name)
        for asset, _ in assets:
            (files / asset.name).replace(destination / asset.name)
        for _, link in assets:
            (links / link).replace(distrib / link)
        write_lastupdate(root)


def main():
    parser = argparse.ArgumentParser(description="Publish an MSYS2 installer release")
    parser.add_argument("release", nargs="?", help="release date (YYYY-MM-DD); defaults to the newest stable release")
    args = parser.parse_args()
    if args.release is not None and not RELEASE_TAG.fullmatch(args.release):
        parser.error("release must be a date in YYYY-MM-DD format")

    root = get_repo_root()
    if root is None:
        parser.error("set MSYS2_REPO_ROOT to the absolute path of the published repository")

    with Github() as github:
        release = select_release(github.get_repo(REPOSITORY), args.release)
        assets = list(installer_assets(release))
        try:
            answer = input(f"Publish {release.tag_name} to {root / 'distrib' / 'x86_64'}? [y/N] ")
        except EOFError:
            answer = ""
        if answer.strip().lower() not in {"y", "yes"}:
            print("Cancelled.")
            return 0
        publish(root, assets)
    return 0
