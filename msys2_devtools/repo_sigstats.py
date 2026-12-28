import argparse
import binascii
import fnmatch
import glob
import os
import struct
from collections import Counter
from datetime import datetime, UTC
from typing import NamedTuple, Iterator
from pathlib import Path

from pgpdump import BinaryData
from pgpdump.utils import PgpdumpException
from tabulate import tabulate
from fastprogress.fastprogress import progress_bar

from msys2_devtools.exttarfile import tarfile
from msys2_devtools.utils import get_repo_root

KNOWN_KEYS = {
    "AD351C50AE085775EB59333B5F92EFC1A47D45A1": "Alexey Pavlov",
    "909F9599D1A2046B21FAEB3C4DF3B7664CA56930": "Ray Donnelly",
    "C65EC8966983541D52B97A16D595C9AB2C51581E": "Martell Malone",
    "87771331B3F1FF5263856A6D974C8BE49078F532": "David Macek",
    "5F944B027F7FE2091985AA2EFA11531AA0AA7F57": "Christoph Reiter",
    "4A6129F4E4B84AE46ED7F635628F528CF3053E04": "David Macek",
}


SHORT_KEYS = {k[-16:]: v for k, v in KNOWN_KEYS.items()}


def get_name(keyid: str) -> str:
    keyid = keyid.upper()
    return KNOWN_KEYS.get(keyid, SHORT_KEYS.get(keyid, "Unknown"))


class Signature(NamedTuple):
    keyid: str
    date: datetime

    @property
    def url(self) -> str:
        return (
            "https://keyserver.ubuntu.com/pks/lookup?op=vindex&fingerprint=on&search=0x"
            + self.keyid
        )

    @property
    def name(self) -> str:
        return get_name(self.keyid)


class SigError(Exception):
    pass


def parse_signature(sig_data: bytes) -> Signature:
    date = None
    keyid = None

    try:
        parsed = BinaryData(sig_data)
    except PgpdumpException as e:
        raise SigError(e)

    for x in parsed.packets():
        if x.raw == 2:
            for sub in x.subpackets:
                if sub.subtype == 2:
                    date = datetime.fromtimestamp(struct.unpack(">I", sub.data)[0], UTC)
                elif sub.subtype == 16 and keyid is None:
                    keyid = binascii.hexlify(sub.data).decode()
                elif sub.subtype == 33:
                    if sub.data[0] != 4:
                        raise SigError("not supported")
                    keyid = binascii.hexlify(sub.data[1:]).decode()

    if keyid is None:
        raise SigError("keyid missing")
    if date is None:
        raise SigError("date missing")

    return Signature(keyid, date)


def find_dbs(target_dir: str | Path) -> list[str]:
    """Recursively look for DB files"""

    db_paths = set()
    target_dir = os.path.realpath(target_dir)
    for root, dirs, files in os.walk(target_dir):
        for name in files:
            if fnmatch.fnmatch(name, "*.db"):
                db_paths.add(os.path.realpath(os.path.join(root, name)))

    return sorted(db_paths)


def get_signature_paths(root_path: str | Path, include_all: bool) -> list[str]:
    dbs = find_dbs(root_path)
    paths = set()
    for db_path in dbs:
        if include_all:
            paths.update(glob.glob(os.path.join(os.path.dirname(db_path), "*.sig")))
            continue
        with tarfile.TarFile.open(db_path, mode="r") as tar:
            for info in tar.getmembers():
                file_name = info.name.rsplit("/", 1)[-1]
                if file_name == "desc":
                    infofile = tar.extractfile(info)
                    if infofile is None:
                        raise ValueError(f"{db_path}: {info.name} is not a readable file")
                    with infofile:
                        infodata = infofile.read().decode()
                    lines = infodata.splitlines()
                    filename = lines[lines.index("%FILENAME%") + 1]
                    paths.add(os.path.join(os.path.dirname(db_path), filename + ".sig"))
    return sorted(paths)


def parse_signatures(paths: list[str]) -> Iterator[tuple[str, Signature]]:
    for p in progress_bar(paths, leave=False):
        with open(p, "rb") as h:
            data = h.read()
        yield (p, parse_signature(data))


def list_stats(root_path: str | Path, include_all: bool) -> None:
    c = Counter()
    paths = get_signature_paths(root_path, include_all)
    for p, sig in parse_signatures(paths):
        c[sig.keyid] += 1

    table_data = []
    for keyid, count in c.most_common():
        name = get_name(keyid)
        table_data.append([count, keyid.upper(), name])

    headers = ["Count", "Key ID", "Name"]
    print(tabulate(table_data, headers=headers, colalign=("right", "right", "left")))


def list_keyid(root_path: str | Path, include_all: bool, keyid: str) -> None:
    table_data = []
    paths = get_signature_paths(root_path, include_all)
    for p, sig in parse_signatures(paths):
        if sig.keyid.upper() == keyid.upper():
            table_data.append([sig.name, sig.date, os.path.relpath(p, root_path)])

    table_data.sort(key=lambda x: x[1])
    headers = ["Name", "Date", "Path"]
    print(tabulate(table_data, headers=headers))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="List info about the package signatures", allow_abbrev=False
    )
    parser.add_argument("root", nargs="?", help="repository directory (default: MSYS2_REPO_ROOT)")
    parser.add_argument("--id", help="list files for a specific key ID")
    parser.add_argument(
        "--all",
        action="store_true",
        default=False,
        help="List all signature files, not just the ones in the repos",
    )
    args = parser.parse_args()
    root = args.root
    if root is None:
        root = get_repo_root()
        if root is None:
            parser.error("specify root or set MSYS2_REPO_ROOT")

    if args.id is None:
        list_stats(root, args.all)
    else:
        list_keyid(root, args.all, args.id)
