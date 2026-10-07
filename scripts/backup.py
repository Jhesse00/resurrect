import argparse
import sqlite3
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="Consistent online SQLite backup")
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    if args.destination.exists():
        raise SystemExit("Destination exists; refusing to overwrite")
    if not args.source.is_file():
        raise SystemExit("Source database missing")
    args.destination.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(f"file:{args.source.as_posix()}?mode=ro", uri=True) as source:
        with sqlite3.connect(args.destination) as target:
            source.backup(target)
    print("Consistent backup created")


if __name__ == "__main__":
    main()
