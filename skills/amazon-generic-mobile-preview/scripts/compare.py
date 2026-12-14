"""Compare two generated site exports by visible slot. Never execute their scripts."""
import argparse
import hashlib
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

from replacements import add_replacements, replacements


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class Slots(HTMLParser):
    def __init__(self, root):
        super().__init__()
        self.root = root
        self.records = {}
        self.counts = {"G": 0, "A": 0}
        self.indexes = {"G": set(), "A": set()}

    def handle_starttag(self, tag, attrs):
        if tag != 'img':
            return
        values = dict(attrs)
        keys = [k for k in ("data-gallery", "data-aplus") if k in values]
        if len(keys) != 1 or len(attrs) != len(values):
            raise ValueError("Unrecognized preview image markup")
        key = keys[0]
        kind = "G" if key == "data-gallery" else "A"
        self.counts[kind] += 1
        slot = f"{kind}{self.counts[kind]:02}"
        index = int(values[key])
        self.indexes[kind].add(index)
        ref = values["src"]
        match = re.fullmatch(r"assets/([0-9a-f]{64})\.(jpg|png|webp|gif|avif)", ref)
        path = self.root / ref
        if not match or path.is_symlink() or not path.is_file():
            raise ValueError("Missing or unsafe file for " + slot)
        digest = sha(path.read_bytes())
        if digest != match[1]:
            raise ValueError("Changed bytes at " + slot)
        self.records[slot] = {"sha256": digest, "tag": self.get_starttag_text(),
                              "index": index}


def profile(export, only):
    root = export / "site"
    html = root / "index.html"
    if any(p.is_symlink() for p in (export, root, html, root / "assets")):
        raise ValueError("Use a real export, not a linked path")
    text = html.read_bytes().decode("utf-8")
    parser = Slots(root)
    parser.feed(text)
    parser.close()
    for kind, count in parser.counts.items():
        if parser.indexes[kind] != set(range(count)):
            raise ValueError("Invalid source indices for " + kind)
    targets = [only] if isinstance(only, str) else only
    if not parser.counts["G"] or not targets:
        raise ValueError("Missing gallery or target slots")
    for slot in targets:
        if slot not in parser.records:
            raise ValueError("Unknown slot: " + slot)
        tag = parser.records[slot]["tag"]
        if text.count(tag) != 1:
            raise ValueError("Ambiguous image position: " + slot)
        # Keep each visible position's original index, even for reordered A+ modules.
        masked, n = re.subn(r' (src|alt)="[^"]*"', r' \1=""', tag)
        if n != 2:
            raise ValueError("Expected src and alt: " + slot)
        text = text.replace(tag, masked)
    return {k: v["sha256"] for k, v in parser.records.items()}, sha(text.encode("utf-8"))


def compare(before, after, only, expected=None):
    files = {only: expected} if isinstance(only, str) else only
    targets = sorted(files)
    old, base = profile(before, targets)
    new, updated = profile(after, targets)
    delta = sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))
    same = base == updated
    matches = {}
    for slot, path in files.items():
        if path is not None:
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"{slot}: expected a regular replacement file")
            matches[slot] = sha(path.read_bytes()) == new[slot]
    expected_match = all(matches.values()) if matches else None
    result = {"ok": same and delta == targets and expected_match is not False,
              "changed": delta, "only": targets[0] if len(targets) == 1 else targets,
              "unchanged_rest": same, "matches_replacement": expected_match,
              "before": old, "after": new}
    if len(targets) > 1:
        result["matches_by_slot"] = matches
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("before", type=Path)
    cli.add_argument("after", type=Path)
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--only", action="append", help="Single visible position, e.g. A02 or G03")
    add_replacements(group)
    cli.add_argument("--expect", type=Path, action="append", help="Original replacement file for --only")
    args = cli.parse_args()
    try:
        if args.replace:
            if args.expect:
                raise ValueError("Use --expect only with --only")
            result = compare(args.before, args.after, replacements(args.replace))
        else:
            if len(args.only) != 1 or len(args.expect or []) > 1:
                raise ValueError("For multiple files, repeat --replace SLOT=FILE")
            result = compare(args.before, args.after, args.only[0], args.expect[0] if args.expect else None)
    except (OSError, TypeError, KeyError, ValueError) as exc:
        result = {"ok": False, "error": str(exc)}
    print(json.dumps(result, ensure_ascii=False))
    return int(not result["ok"])


if __name__ == "__main__":
    sys.exit(main())
