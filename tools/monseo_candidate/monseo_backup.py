"""Copy a MonSEO database consistently to a new, private file."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path


def copy_database(source, target):
    source = Path(source).resolve(strict=True)
    target = Path(target)
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
        src.execute("SELECT id FROM tasks LIMIT 1")
        target.touch(mode=0o600, exist_ok=False)
        try:
            with closing(sqlite3.connect(target)) as dst:
                src.backup(dst)
                if (
                    dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
                    or dst.execute("PRAGMA foreign_key_check").fetchone()
                ):
                    raise ValueError("Copia inconsistente")
        except Exception:
            target.unlink()
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("target")
    copy_database(**vars(parser.parse_args()))
