"""Compare two generated site exports by visible slot. Never execute their scripts."""
import argparse
import hashlib
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path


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
    if not parser.counts["G"] or only not in parser.records:
        raise ValueError("Missing gallery or unknown slot")
    item = parser.records[only]
    tag = item["tag"]
    if text.count(tag) != 1:
        raise ValueError("Ambiguous image position")
    # Permit only the selected source and its alt. Keep the original A+ index.
    masked, n = re.subn(r' (src|alt)="[^"]*"', r' \1=""', tag)
    if n != 2:
        raise ValueError("Expected src and alt")
    surrounding = sha(text.replace(tag, masked).encode("utf-8"))
    return {k: v["sha256"] for k, v in parser.records.items()}, surrounding


def compare(before, after, only, expected=None):
    old, base = profile(before, only)
    new, updated = profile(after, only)
    delta = sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))
    same = base == updated
    expected_match = None
    if expected is not None:
        if expected.is_symlink() or not expected.is_file():
            raise ValueError("Expected a regular replacement file")
        expected_match = sha(expected.read_bytes()) == new[only]
    return {"ok": same and delta == [only] and expected_match is not False,
            "changed": delta, "only": only, "unchanged_rest": same,
            "matches_replacement": expected_match, "before": old, "after": new}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("before", type=Path)
    cli.add_argument("after", type=Path)
    cli.add_argument("--only", required=True, help="Visible position, e.g. A02 or G03")
    cli.add_argument("--expect", type=Path, help="Original replacement file")
    args = cli.parse_args()
    try:
        result = compare(args.before, args.after, args.only, args.expect)
    except (OSError, TypeError, KeyError, ValueError) as exc:
        result = {"ok": False, "error": str(exc)}
    print(json.dumps(result, ensure_ascii=False))
    return int(not result["ok"])


if __name__ == "__main__":
    sys.exit(main())
