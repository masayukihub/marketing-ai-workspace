#!/usr/bin/env python3
"""Offline observations for Japanese email drafts. Read files only, never follow links."""

import argparse
import json
import re
from collections import defaultdict
from datetime import date
from unicodedata import normalize
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit


VOID = set("area base br col embed hr img input link meta param source track wbr".split())
HIDDEN = re.compile(r"(?:display\s*:\s*none|visibility\s*:\s*hidden|mso-hide\s*:\s*all|max-height\s*:\s*0(?:px)?\b)", re.I)
PREVIEW = re.compile(r"pre[-_ ]?header|preview(?:[-_ ]?text)?", re.I)
TEMPLATE = re.compile(r"{{|{%|\$\{|\*\||\[\[|%%|%[a-z_]{3,}%", re.I)
CHANNELS = {
    "Amazon": (r"amazon|アマゾン", ("amazon.co.jp", "amazon.com", "amzn.to", "amzn.asia")),
    "楽天": (r"楽天|rakuten", ("rakuten.co.jp", "rakuten.ne.jp", "r10.to")),
    "Yahoo!": (r"yahoo|ヤフー", ("shopping.yahoo.co.jp",)),
    "公式": (r"公式(?:サイト|ストア|オンラインショップ|ショップ)", ("switchbot.jp", "switch-bot.com")),
}


def excerpt(value):
    """Never echo raw URL paths, queries, credentials or email addresses as labels."""
    value = " ".join(re.sub(r"[\u200b-\u200f\ufeff]", "", value).split())[:512]
    value = re.sub(r"(?:https?://|//|mailto:|tel:|data:)\S+|\S+@\S+|\S*[?&]\S+=\S*", "[…]", value, flags=re.I)
    return re.sub(r"[A-Za-z0-9_=-]{32,}", "[…]", value)[:180]


def target(raw):
    # Only return a hostname or a short, conventional variable name, never a URL.
    if not raw or raw == "#" or raw[:11].lower() == "javascript:":
        return {"kind": "temporary"}
    if raw.startswith("#"):
        return {"kind": "fragment"}
    if raw[:5].lower() == "data:":
        return {"kind": "base64" if ";base64," in raw[:160].lower() else "data"}
    if TEMPLATE.search(raw.split("?", 1)[0]):
        match = re.fullmatch(r"{{\s*([A-Z][A-Z0-9_]{0,36}_(?:URL|LINK))\s*}}", raw)
        return {"kind": "template", "variable": match[1] if match else None}
    try:
        parts = urlsplit(raw)
        host = parts.hostname
    except ValueError:
        return {"kind": "invalid"}
    if parts.scheme in ("tel", "mailto", "cid"):
        return {"kind": parts.scheme if parts.path else "temporary"}
    if not parts.scheme and not host:
        return {"kind": "relative"}
    if parts.scheme not in ("http", "https", "") or not host or not re.fullmatch(r"[\w.-]+", host):
        return {"kind": "invalid"}
    host = host.rstrip(".")
    if re.search(r"(?:^|\.)(?:localhost|example\.(?:com|org|net)|invalid)$", host):
        return {"kind": "temporary", "domain": host}
    return {"kind": parts.scheme or "protocol_relative", "domain": host}


def mismatch(label, domain):
    # Treat unfamiliar domains and tracking redirects as unknown, not a mismatch.
    expected = [name for name, (pattern, _) in CHANNELS.items() if re.search(pattern, label, re.I)]
    if len(expected) > 1 and "公式" in expected:
        expected.remove("公式")
    for name, (_, domains) in CHANNELS.items():
        if len(expected) == 1 and expected[0] != name and any(
            domain in (suffix, "www." + suffix) or (name != "公式" and domain.endswith("." + suffix))
            for suffix in domains
        ):
            return {"label_channel": expected[0], "domain_channel": name}


WEEKDAYS = "月火水木金土日"
CALENDAR = re.compile(
    r"(?<![0-9/年.-])(?:(?P<year>[0-9]{4})\s*[年/.-]\s*)?"
    r"(?P<month>[0-9]{1,2})\s*[月/.-]\s*(?P<day>[0-9]{1,2})\s*日?\s*"
    r"\(\s*(?P<weekday>[月火水木金土日])(?:曜(?:日)?)?(?:[・\s]+祝)?\s*\)"
)


class Audit(HTMLParser):
    def __init__(self, year=None):
        super().__init__()
        self.title, self.previews, self.links, self.images = [], [], [], []
        self.duplicates, self.risks = defaultdict(list), defaultdict(list)
        self.stack = [("", None, False, None, None)]
        self.body_started = False
        self.year = year
        self.calendar = []

    def inspect_dates(self, content, source, line, module):
        for m in CALENDAR.finditer(normalize("NFKC", content)):
            year = int(m["year"]) if m["year"] else self.year
            entry = dict(source=source, line=line, module_id=module, year=year,
                         month=int(m["month"]), day=int(m["day"]), weekday=m["weekday"],
                         year_source="text" if m["year"] else ("supplied" if year else "unknown"))
            self.calendar.append(entry)
            if year is None:
                continue
            try:
                actual = date(year, entry["month"], entry["day"])
            except ValueError:
                self.risks["invalid_date"].append(entry)
                continue
            entry["expected"] = WEEKDAYS[actual.weekday()]
            if entry["expected"] != entry["weekday"]:
                self.risks["weekday_mismatch"].append(entry)

    def handle_starttag(self, tag, attrs):
        attr = {k: v or "" for k, v in attrs}
        _, module, hidden, link, preview = self.stack[-1]
        fallback = attr.get("id", "") if tag in ("section", "article", "footer", "header") else ""
        module = excerpt(attr.get("data-module-id", "") or fallback) or module
        loc = {"line": self.getpos()[0], "module_id": module}
        if tag == "meta" and PREVIEW.search(attr.get("name", "")):
            self.previews.append(dict(loc, source="meta", text=[attr.get("content", "")]))
        explicit = PREVIEW.search(attr.get("class", "") + " " + attr.get("id", ""))
        concealed = "hidden" in attr or bool(HIDDEN.search(attr.get("style", "")))
        if preview is None and (explicit or (concealed and not hidden and not self.body_started)):
            preview = dict(loc, source="named" if explicit else "early_hidden", text=[])
            self.previews.append(preview)
        hidden = hidden or concealed or tag in ("head", "style", "script", "template")
        if tag in ("a", "img"):
            image = tag == "img"
            items = self.images if image else self.links
            ref = ("I" if image else "L") + str(len(items) + 1)
            raw = attr.get("src" if image else "href", "").strip()
            item = dict(loc, id=ref, hidden=hidden, **target(raw))
            items.append(item)
            kind = item["kind"]
            if kind in ("temporary", "invalid", "relative", "template", "base64"):
                self.risks[("image_" if image else "link_") + kind].append(ref)
            if image:
                item["alt"] = excerpt(attr["alt"]) if "alt" in attr else None
                if item["alt"] is None:
                    self.risks["missing_alt"].append(ref)
                if re.search(r"placeholder|dummyimage|placehold\.co|仮画像", raw[:250] + " " + (item["alt"] or ""), re.I):
                    self.risks["possible_placeholder_image"].append(ref)
                if link is not None and not hidden:
                    link["images"].append(ref)
            else:
                link = item
                link.update(text=[], images=[])
                if raw and kind not in ("temporary", "invalid"):
                    self.duplicates[raw].append(ref)
        if tag == "br":
            self.handle_data(" ")
        if tag not in VOID:
            self.stack.append((tag, module, hidden, link, preview))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        tag, module, hidden, link, preview = self.stack[-1]
        if tag in ("style", "script", "template"):
            return
        if tag == "title":
            self.title.append(data)
        elif preview is not None:
            preview["text"].append(data)
        if not hidden and tag != "title":
            if preview is None:
                self.inspect_dates(data, "body", self.getpos()[0], module)
            if data.strip():
                self.body_started = True
            if link is not None:
                link["text"].append(data)

    def report(self):
        clues = {
            "repeated_targets": [ids for ids in self.duplicates.values() if len(ids) > 1],
            "empty_alt": [img["id"] for img in self.images if img["alt"] == ""],
            "image_only_links": [], "unsubscribe": [], "contact": [],
        }
        alts = {img["id"]: img["alt"] or "" for img in self.images}
        for link in self.links:
            link["text"] = excerpt("".join(link["text"]))
            if link["hidden"]:
                continue
            ref = link["id"]
            if link["images"] and not link["text"]:
                clues["image_only_links"].append(ref)
            label = link["text"] or " ".join(alts[i] for i in link["images"])
            if re.search(r"配信(?:の)?(?:停止|解除)|登録解除|購読解除|unsubscribe", label + (link.get("variable") or ""), re.I):
                clues["unsubscribe"].append(ref)
            if link["kind"] in ("mailto", "tel") or re.search(r"お?問(?:い)?合(?:わ)?せ|サポート|contact", label, re.I):
                clues["contact"].append(ref)
            conflict = mismatch(label, link.get("domain", ""))
            if conflict:
                self.risks["channel_mismatch"].append(dict(id=ref, **conflict))
        for p in self.previews:
            p["text"] = excerpt("".join(p["text"]))
            self.inspect_dates(p["text"], "preview", p["line"], p["module_id"])
        for img in self.images:
            if not img["hidden"] and img["alt"]:
                self.inspect_dates(img["alt"], img["id"], img["line"], img["module_id"])
        clues["calendar"] = self.calendar
        return {
            "title": excerpt("".join(self.title)),
            "preview_candidates": [p for p in self.previews if p["text"]],
            "counts": {"links": len(self.links), "images": len(self.images),
                       "base64_images": len(self.risks.get("image_base64", []))},
            "links": self.links, "images": self.images, "clues": clues, "risks": self.risks,
        }


def audit(path, year=None):
    result = {"file": path.name}
    try:
        raw = path.read_bytes()
        result["bytes"] = len(raw)
        charset = re.search(rb"""<meta\s[^>]*?charset\s*=\s*['"]?([\w-]+)""", raw[:4096], re.I)
        encoding = charset[1].decode("ascii").lower() if charset else "utf-8-sig"
        encoding = {"shift_jis": "cp932", "shift-jis": "cp932", "sjis": "cp932"}.get(encoding, encoding)
        parser = Audit(year)
        parser.feed(raw.decode(encoding))
        parser.close()
        result.update(parser.report())
    except (OSError, LookupError, ValueError, AssertionError) as exc:
        result["error"] = type(exc).__name__
    return result


def template_usage(files):
    """Group only recognized variable names. Multiple matches do not imply one final link."""
    groups = defaultdict(list)
    for pos, item in enumerate(files, 1):
        for link in item.get("links", []):
            name = link.get("variable")
            if name:
                groups[name].append(dict(file_no=pos, link_id=link["id"], hidden=link["hidden"]))
    return [{"variable": name, "locations": locations} for name, locations in groups.items()]


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("files", nargs="+", type=Path)
    args.add_argument("--year", type=int, help="Known single year for dates without an explicit year")
    opts = args.parse_args()
    if opts.year is not None and not 1000 <= opts.year <= 9999:
        args.error("use a four-digit year")
    files = [audit(path, opts.year) for path in opts.files]
    print(json.dumps({
        "scope": "仅静态 HTML 线索。风险需复核，不能据此批准发送。",
        "untested": ["真实件名与收件箱预览", "CSS 渲染、图片内文字及客户端兼容性",
                     "模板替换、跳转终点、资源可用性、退订与联系流程", "优惠、受众与发送配置"],
        "files": files, "template_usage": template_usage(files),
    }, ensure_ascii=False, indent=2))
    return int(any("error" in f for f in files))


if __name__ == "__main__":
    raise SystemExit(main())
