"""Back up operational metadata and rehearse recovery in a fresh directory."""

import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

FILES = (
    "state.json", "harness-state.json", "publisher.sqlite3", "monseo/monseo.sqlite3",
    "operations.sqlite", ".captia-connect-device", "recording-activity.json", "wab/sessions.sqlite3",
)


def checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def validate(path):
    if path.suffix == ".sqlite3" or path.suffix == ".sqlite":
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("Invalid SQLite snapshot")
    elif path.suffix == ".json":
        json.loads(path.read_bytes())


def backup(source, archive, wab=None):
    source, archive = Path(source).resolve(), Path(archive).resolve()
    if not source.is_dir() or archive.exists():
        raise ValueError("Source must exist and archive must be new")
    with tempfile.TemporaryDirectory(dir=archive.parent) as scratch:
        stage = Path(scratch)
        manifest = {}
        for name in FILES:
            original = Path(wab).resolve() if name == FILES[-1] and wab else source / name
            if name == FILES[-1] and not wab:
                continue
            if not original.is_file():
                continue
            if name != FILES[-1] and (original.is_symlink() or not original.resolve().is_relative_to(source)):
                raise ValueError("Backup source escapes the library")
            copy = stage / name
            copy.parent.mkdir(parents=True, exist_ok=True)
            if copy.suffix in (".sqlite", ".sqlite3"):
                with closing(sqlite3.connect(original.resolve().as_uri() + "?mode=ro", uri=True)) as live:
                    with closing(sqlite3.connect(copy)) as snapshot:
                        live.backup(snapshot)
            else:
                copy.write_bytes(original.read_bytes())
            validate(copy)
            manifest[name] = checksum(copy)
        if "state.json" not in manifest:
            raise ValueError("The library state was not found")
        candidate = stage / "archive.zip"
        with ZipFile(candidate, "x", compression=ZIP_DEFLATED) as output:
            for name in manifest:
                output.write(stage / name, name)
            output.writestr("manifest.json", json.dumps(manifest, sort_keys=True))
        with ZipFile(candidate) as output:
            if output.testzip() is not None:
                raise ValueError("Archive CRC failed")
        os.link(candidate, archive)
    return manifest


def restore(archive, destination):
    destination = Path(destination).absolute()
    if destination.exists():
        raise ValueError("Restore destination must be new")
    with ZipFile(archive) as source, tempfile.TemporaryDirectory(dir=destination.parent) as scratch:
        names = source.namelist()
        manifest = json.loads(source.read("manifest.json"))
        if (not isinstance(manifest, dict) or "state.json" not in manifest or
                not set(manifest) <= set(FILES) or sorted(names) != sorted([*manifest, "manifest.json"])):
            raise ValueError("Invalid archive manifest")
        stage = Path(scratch) / "recovered"
        stage.mkdir()
        for name, expected in manifest.items():
            output = stage / name
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(source.read(name))
            if checksum(output) != expected:
                raise ValueError("Snapshot checksum mismatch")
            validate(output)
        stage.rename(destination)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    create = sub.add_parser("backup")
    create.add_argument("source", type=Path)
    create.add_argument("archive", type=Path)
    create.add_argument("--wab", type=Path)
    recover = sub.add_parser("restore")
    recover.add_argument("archive", type=Path)
    recover.add_argument("destination", type=Path)
    args = parser.parse_args()
    result = backup(args.source, args.archive, args.wab) if args.action == "backup" else restore(
        args.archive, args.destination)
    print(json.dumps(result, sort_keys=True))
