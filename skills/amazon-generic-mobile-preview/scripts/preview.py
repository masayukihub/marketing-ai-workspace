#!/usr/bin/env python3
"""Build local mobile previews. Keep originals in an append-only project asset store."""
import argparse
import base64
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import warnings
from html.parser import HTMLParser
from pathlib import Path

from PIL import Image, ImageOps
from render import render
from replacements import add_replacements, replacements

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = Path("data/listing-assets.json")
TEMPLATE = ("index.html", "app.js", "styles.css")
SUPPORTED = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "GIF": "gif", "AVIF": "avif"}
SUFFIXES = set(SUPPORTED.values()) | {"jpeg"}
FIELDS = ("title", "brand", "description", "delivery", "price")
GROUPS = ("images", "aPlusImages")
HERO = re.compile(r"(?:^|[^a-z0-9])(?:hero|cover|main)(?=$|[^a-z0-9])|主图|主圖|メイン画像", re.I)
warnings.simplefilter("error", Image.DecompressionBombWarning)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def natural(path):
    key = tuple((0, int(s)) if s.isdigit() else (1, s)
                for s in re.split(r"([0-9]+)", path.name.casefold()))
    return key, path.name


def separate(a, b):
    return a != b and a not in b.parents and b not in a.parents


def validate_image(raw, label):
    with Image.open(io.BytesIO(raw)) as image:
        fmt = image.format
        require(fmt in SUPPORTED and not getattr(image, "is_animated", False),
                f"Only still JPEG/PNG/WebP/GIF/AVIF supported: {label}")
        image.load()
        return fmt, list(image.size)


def data_uri(raw, fmt):
    return "data:image/" + fmt.lower() + ";base64," + base64.b64encode(raw).decode("ascii")


def light_uri(raw, fmt):
    """Prefer a reduced WebP only when smaller. Avoid re-encoding small lossy files."""
    with Image.open(io.BytesIO(raw)) as image:
        if fmt in ("WEBP", "AVIF", "JPEG") and image.width <= 1125 and image.height <= 1800:
            return data_uri(raw, fmt)
        image = ImageOps.exif_transpose(image)
        image.thumbnail((1125, 1800), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        image.convert("RGBA").save(out, format="WEBP", quality=90, method=4)
        if out.tell() < len(raw):
            return data_uri(out.getvalue(), "WEBP")
    return data_uri(raw, fmt)


def images_in(folder, notes, *, gallery=False, main=None, legacy=False):
    require(folder.is_dir(), f"Missing source folder: {folder}")
    entries = sorted((x for x in folder.iterdir() if not x.name.startswith(".")), key=natural)
    files = [x for x in entries if x.suffix.lower()[1:] in SUFFIXES and x.is_file()]
    skipped = [x.name for x in entries if x not in files]
    if skipped:
        notes.append({"ignored_in_" + folder.name: skipped})
    require(files, f"No supported images: {folder}")
    require(not any(x.is_symlink() for x in files), "Use regular image files, not symlinks")
    if gallery:
        heroes = [x for x in files if HERO.search(x.stem)]
        if main:
            require(any(x.name == main for x in files), "--main must match a source filename")
            heroes = [folder / main]
        if legacy:
            require(len(files) == 9 and len(heroes) == 1,
                    "Light Bars requires one designated main image and 8 secondary images")
        if len(heroes) == 1:
            files.insert(0, files.pop(files.index(heroes[0])))
        else:
            notes.append(f"{len(heroes)} explicit main images. Using natural order: {files[0].name}")
    return files


def import_image(path, project, alts):
    require(path.is_file() and not path.is_symlink(), f"Invalid source: {path}")
    raw = path.read_bytes()
    fmt, size = validate_image(raw, path.name)
    sha = digest(raw)
    ref = "assets/" + sha + "." + SUPPORTED[fmt]
    target = project / ref
    require(not target.is_symlink(), "Invalid asset path")
    if not target.exists():
        with target.open("xb") as dest:
            dest.write(raw)
    require(digest(target.read_bytes()) == sha, f"Copy mismatch: {path.name}")
    return dict(src=ref, sha256=sha, original=path.name, size=size, alt=alts.get(path.name, ""))


def validate(data):
    require(isinstance(data, dict) and data.get("schema") == "mobile-preview/2",
            "Unknown project format. Leave it intact and import a copy using the migration guide.")
    require(all(isinstance(data.get(k, ""), str) for k in FIELDS) and data.get("title", "").strip(),
            "Provide a non-empty title and use plain text for product fields")
    require(isinstance(data.get("styles", []), list) and
            all(isinstance(v, str) for v in data.get("styles", [])), "styles must be a text list")
    require(all(isinstance(data.get(k), list) for k in GROUPS) and data["images"], "Missing gallery")
    if data.get("profile") == "light-bars":
        require(len(data["images"]) == 9, "Light Bars requires 9 images")
    mods = data.get("aPlusModules", {})
    require(isinstance(mods, dict), "aPlusModules must be an object")
    n = len(data["aPlusImages"])
    order = mods.get("order", list(range(n)))
    require(isinstance(order, list) and all(type(i) is int for i in order)
            and sorted(order) == list(range(n)), "A+ order must contain each zero-based index once")
    titles = mods.get("navTitles", [])
    require(isinstance(titles, list) and len(titles) in (0, n) and
            all(isinstance(t, str) for t in titles), "Use one nav title per A+ image, or leave blank")
    for entry in data["images"] + data["aPlusImages"]:
        require(isinstance(entry, dict) and isinstance(entry.get("alt", ""), str)
                and re.fullmatch(r"assets/[0-9a-f]{64}\.(jpg|png|webp|gif|avif)", entry["src"]),
                "Invalid asset entry")
    return order


def load_project(project):
    require(project.is_dir(), f"Project does not exist: {project}")
    for name in (*TEMPLATE, "assets", "data", MANIFEST):
        p = project / name
        require(p.exists() and not p.is_symlink(), f"Missing or unsafe project component: {name}")
    data = json.loads((project / MANIFEST).read_text(encoding="utf-8-sig"))
    validate(data)
    return data


def save_manifest(project, data):
    path = project / MANIFEST
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(f.name, path)


def prepare(args, project, notes, imports):
    alts = {}
    if args.command == "create":
        for name in TEMPLATE:
            shutil.copyfile(ROOT / "assets/frontend-template" / name, project / name)
        if args.responsive:
            with (project / "styles.css").open("a", encoding="utf-8") as f:
                f.write((ROOT / "assets/frontend-template/responsive.css").read_text(encoding="utf-8"))
        (project / "assets").mkdir()
        (project / "data").mkdir()
        data = json.loads(args.meta.read_text(encoding="utf-8-sig")) if args.meta else {}
        require(isinstance(data, dict), "Expected a JSON object")
        unknown = set(data) - set(FIELDS) - {"styles", "aPlusModules", "alts"}
        require(not unknown, f"Unrecognized metadata: {sorted(unknown)}")
        alts = data.pop("alts", {})
        require(isinstance(alts, dict), "alts must map filenames to text")
        data.update(schema="mobile-preview/2", profile="light-bars" if args.light_bars else "generic",
                    images=[], aPlusImages=[])
        if args.title is not None:
            data["title"] = args.title
        if args.brand is not None:
            data["brand"] = args.brand
        if args.aplus:
            data["aPlusImages"] = [import_image(p, imports, alts) for p in images_in(args.aplus, notes)]
    else:
        data = load_project(project)
    if args.command in ("create", "update"):
        if args.images:
            files = images_in(args.images, notes, gallery=True, main=args.main,
                              legacy=data.get("profile") == "light-bars")
            old = {e["sha256"]: e for e in data["images"]}
            fresh = [import_image(p, imports, alts) for p in files]
            for e in fresh:
                if e["sha256"] in old:
                    e["alt"] = old[e["sha256"]].get("alt", "")
            data["images"] = fresh
        else:
            require(not args.main, "--main applies to a full gallery")
            order = validate(data)
            targets = {}
            for slot in args.files:
                index = int(slot[1:]) - 1
                if slot.startswith("A"):
                    require(index < len(order), f"{slot}: A+ slot is out of range")
                    targets[slot] = (data["aPlusImages"], order[index])
                else:
                    require(index < len(data["images"]), f"{slot}: Gallery slot is out of range")
                    targets[slot] = (data["images"], index)
            # Decode and check the entire batch in temporary storage before applying any edits.
            staged = {}
            seen = {}
            for slot, (items, index) in targets.items():
                path = args.files[slot]
                try:
                    item = import_image(path, imports, {})
                except (OSError, ValueError, Image.DecompressionBombWarning, Image.DecompressionBombError) as exc:
                    raise ValueError(f"{slot}: invalid image {path}: {exc}") from exc
                sha = item["sha256"]
                if sha == items[index]["sha256"]:
                    require(len(targets) == 1, f"{slot}: replacement is unchanged")
                    continue
                if sha in seen:
                    raise ValueError(f"{slot}: duplicate replacement image for {seen[sha]}")
                seen[sha] = slot
                staged[slot] = item
            for slot, item in staged.items():
                items, index = targets[slot]
                items[index] = item
            if staged:
                notes.append("Check the replacement image and refresh its alt text if applicable."
                             if len(targets) == 1 else "Check images and alt text: " + ", ".join(staged))
    validate(data)
    return data


class Sources(HTMLParser):
    def __init__(self):
        super().__init__()
        self.images = {"data-gallery": [], "data-aplus": []}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "img":
            for key in self.images:
                if key in attrs:
                    self.images[key].append(attrs.get("src"))
                    return
        for key in ("src", "href", "srcset", "action", "poster"):
            if attrs.get(key):
                require(attrs[key].startswith(("#", "data:")), "Unexpected dependency in preview")


def build(project, data, output, name, notes, verify=False, pending=None):
    order = validate(data)
    report = {}
    seen = set()

    def emit(rel, raw):
        path = output / rel
        require(not path.is_symlink() and path.resolve().is_relative_to(output), f"Unsafe path: {rel}")
        if not verify:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        require(path.read_bytes() == raw, f"Output mismatch: {rel}")
        report[rel] = len(raw)

    variants = [{**{k: data[k] for k in (*FIELDS, "styles", "aPlusModules") if k in data},
                 "images": [], "aPlusImages": []} for _ in range(3)]
    for key in GROUPS:
        for i, e in enumerate(data[key]):
            src = project / e["src"]
            require(not src.is_symlink(), f"Unsafe input: {src.name}")
            if pending and not src.exists():
                src = pending / e["src"]
            raw = src.read_bytes()
            fmt, size = validate_image(raw, src.name)
            sha = digest(raw)
            require(sha == e["sha256"] == src.stem and size == e["size"] and
                    src.suffix == "." + SUPPORTED[fmt], f"Changed asset: {e['src']}")
            if sha in seen:
                notes.append(f"Repeated image retained: {key}[{i}]")
            else:
                emit("site/" + e["src"], raw)
                seen.add(sha)
            label = "商品画像" if key == "images" else "商品紹介"
            for view, url in zip(variants, (data_uri(raw, fmt), light_uri(raw, fmt), e["src"])):
                view[key].append({"src": url, "alt": e.get("alt") or f"{data['title']} {label} {i+1}"})

    for rel, view in zip((name + ".html", name + "-Feishu.html", "site/index.html"), variants):
        html = render(project, view)
        parser = Sources()
        parser.feed(html)
        parser.close()
        require(parser.images["data-gallery"] == [e["src"] for e in view["images"]]
                and parser.images["data-aplus"] == [view["aPlusImages"][i]["src"] for i in order],
                f"Incorrect image count, order or content: {rel}")
        emit(rel, html.encode("utf-8"))
    files = {p.relative_to(output).as_posix() for p in output.rglob("*") if p.is_file() or p.is_symlink()}
    require(files == set(report), "Output is not a clean build directory")
    return {"gallery": [e["original"] for e in data["images"]], "aplus": len(order),
            "detail_order": [data["aPlusImages"][i]["original"] for i in order],
            "unique_images": len(seen), "html_bytes": {k:v for k,v in report.items() if k.endswith(".html")},
            "notes": notes}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    for command in ("create", "update", "build", "verify"):
        p = commands.add_parser(command)
        p.add_argument("--project", type=Path, required=True)
        p.add_argument("--out", type=Path, required=True)
        p.add_argument("--name", default="preview")
        if command == "create":
            p.add_argument("--images", type=Path, required=True)
            p.add_argument("--meta", type=Path)
            p.add_argument("--title")
            p.add_argument("--brand")
            p.add_argument("--aplus", type=Path)
            p.add_argument("--light-bars", action="store_true")
            p.add_argument("--responsive", action="store_true",
                           help="Build fluid phone + two-column desktop instead of the 375px frame")
        if command == "update":
            group = p.add_mutually_exclusive_group(required=True)
            group.add_argument("--images", type=Path)
            add_replacements(group)
        if command in ("create", "update"):
            p.add_argument("--main")
    args = cli.parse_args()
    name = args.name
    require(re.fullmatch(r"[\w][\w. -]{0,119}", name), "Use a simple preview name without paths")
    require(not args.project.is_symlink() and not args.out.is_symlink(), "Use real directories")
    project, out = args.project.resolve(), args.out.resolve()
    require(separate(project, out), "Keep project and output in separate folders")
    args.files = replacements(getattr(args, "replace", None) or [])
    sources = [getattr(args, key, None) for key in ("images", "aplus", "meta")]
    sources.extend(args.files.values())
    for src in filter(None, sources):
        require(src.exists() and separate(src.resolve(), project) and separate(src.resolve(), out),
                f"Keep inputs outside project and output: {src}")
    if getattr(args, "aplus", None):
        require(separate(args.images.resolve(), args.aplus.resolve()), "Use separate gallery and A+ folders")
    create = args.command == "create"
    notes = []
    if args.command == "verify":
        report = build(project, load_project(project), out, name, notes, verify=True)
    else:
        require(not out.exists(), "Use a new output folder per revision")
        require(not create or not project.exists(), "Project already exists. Use update or a new path")
        if create:
            project.parent.mkdir(parents=True, exist_ok=True)
        else:
            require(project.is_dir(), f"Project does not exist: {project}")
        out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=out.parent) as work:
            stage = Path(work) / "out"
            with tempfile.TemporaryDirectory(dir=project.parent) as work_project:
                target = Path(work_project) / "project" if create else project
                if create:
                    target.mkdir()
                pending = None
                if args.command == "update":
                    pending = Path(work_project) / "new"
                    (pending / "assets").mkdir(parents=True)
                data = prepare(args, target, notes, pending or target)
                report = build(target, data, stage, name, notes, pending=pending)
                if pending:
                    for asset in (pending / "assets").iterdir():
                        dest = target / "assets" / asset.name
                        if not dest.exists():
                            asset.rename(dest)
                if create:
                    save_manifest(target, data)
                    target.rename(project)
                stage.rename(out)
                if args.command == "update":
                    save_manifest(project, data)
    print(json.dumps({"command": args.command, "output": str(out), **report}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as exc:
        sys.exit(f"Preview error: {exc}")
