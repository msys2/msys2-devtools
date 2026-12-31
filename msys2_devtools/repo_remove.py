import argparse
from pathlib import Path

import requests

from .repo_common import REPOSITORIES, test_signing, update_database
from .utils import get_gpg_key, require_repo_root, write_lastupdate


REMOVALS_URL = "https://packages.msys2.org/api/removals"
REMOVAL_REPOS = {**REPOSITORIES, "msys": REPOSITORIES["msys/x86_64"]}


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
        if not isinstance(repo, str) or repo not in REMOVAL_REPOS:
            raise ValueError(f"Unknown repository in pending removals: {repo!r}")
        if repo == "msys":
            repo = "msys/x86_64"
        grouped.setdefault(repo, []).append(entry["name"])
    return {repo: list(dict.fromkeys(names)) for repo, names in grouped.items()}


def remove_packages(root: Path, repo: str, packages: list[str]) -> None:
    if repo not in REMOVAL_REPOS:
        raise ValueError(f"Unknown repository: {repo!r}")
    packages = list(dict.fromkeys(packages))
    if not packages:
        raise ValueError("Specify at least one package to remove")

    path, dbname = REMOVAL_REPOS[repo]
    key = get_gpg_key()
    print(f"==> {path}", flush=True)
    test_signing(root, key)
    update_database(root / path, dbname, key, remove=packages)
    write_lastupdate(root)


def main() -> None:
    parser = argparse.ArgumentParser(description="Remove packages from a repository database", allow_abbrev=False)
    parser.add_argument("repo", choices=REMOVAL_REPOS)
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
