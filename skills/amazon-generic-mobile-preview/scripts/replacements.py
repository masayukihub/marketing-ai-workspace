"""Shared CLI mapping for editable previews and read-only export comparisons."""
import re
from pathlib import Path


def add_replacements(group):
    group.add_argument("--replace", action="append", metavar="SLOT=FILE",
                       help="Repeat for visible positions, e.g. --replace G03=x.png --replace A02=y.png")


def replacements(specs):
    files = {}
    for spec in specs:
        name, _, filename = spec.partition("=")
        if not re.fullmatch(r"[GA][0-9]+", name) or not filename.strip():
            raise ValueError(f"Use --replace G02=FILE or A02=FILE: {spec}")
        number = int(name[1:])
        if number < 1:
            raise ValueError(f"Slots start at 1: {name}")
        slot = f"{name[0]}{number:02}"
        if slot in files:
            raise ValueError(f"Duplicate slot: {slot}")
        path = Path(filename)
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"{slot}: expected a regular replacement file: {path}")
        files[slot] = path
    return files
