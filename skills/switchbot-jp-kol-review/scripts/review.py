"""为文章和字幕建立定位索引，比较两版正文。只读，结果写到标准输出。"""
import argparse
from collections import defaultdict, deque
from difflib import SequenceMatcher
from pathlib import Path
import re
import sys
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile


def paragraphs(source):
    with ZipFile(source) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    w = root.tag.removesuffix("document")
    body = root.find(w + "body")
    if body is None:
        raise ValueError("DOCX 缺少正文")
    # 移除整棵子树，避免嵌套文本框重复计入正文段号。
    skip = {w + name for name in ("del", "moveFrom", "drawing", "pict", "txbxContent", "object", "pPr")}
    for node in body.iter():
        if node.tag in skip:
            node.clear()
    breaks = {w + "br": "⏎", w + "cr": "⏎", w + "tab": " "}
    for i, para in enumerate(body.iter(w + "p"), 1):
        text = "".join((n.text or "") if n.tag == w + "t" else breaks.get(n.tag, "")
                       for n in para.iter())
        if text.strip():
            yield f"P{i}", text


def milliseconds(stamp):
    parts = re.split(r"[:,.]", stamp)
    h, m, s, ms = map(int, (["0"] if len(parts) == 3 else []) + parts)
    return ((h * 60 + m) * 60 + s) * 1000 + ms


def subtitles(text, vtt):
    hours = r"(?:[0-9]{2,}:)?" if vtt else r"[0-9]{2,}:"
    stamp = hours + r"[0-5][0-9]:[0-5][0-9]" + (r"\." if vtt else r"[,.]") + r"[0-9]{3}"
    timing = re.compile(rf"({stamp})\s+-->\s+({stamp})(?:\s+[\w-]+:\S+)*")
    count = 0
    for number, block in enumerate(re.split(r"\n(?:[ \t]*\n)+", text.strip()), 1):
        lines = block.splitlines()
        if vtt and lines and re.fullmatch(r"(?:NOTE|STYLE|REGION)(?:[ \t].*)?", lines[0]):
            continue
        if vtt and number == 1 and lines and re.fullmatch(r"WEBVTT(?:[ \t].*)?", lines[0]):
            if "-->" in block:
                raise ValueError("WEBVTT 文件头与字幕之间需要空行")
            continue
        pos = 0 if lines and "-->" in lines[0] else 1  # 可选序号或 cue ID
        match = timing.fullmatch(lines[pos].strip()) if pos < len(lines) else None
        if not match or any("-->" in line for line in lines[pos + 1:]):
            raise ValueError(f"字幕块 {number} 时间码无效或缺少分隔空行")
        start, end = match.groups()
        if milliseconds(start) >= milliseconds(end):
            raise ValueError(f"字幕块 {number} 结束时间码须晚于开始时间码")
        if pos + 1 == len(lines):
            raise ValueError(f"字幕块 {number} 缺少正文")
        count += 1
        yield f"{start} --> {end}", "⏎".join(lines[pos + 1:])
    if not count:
        raise ValueError("没有可读取的字幕")


def read(path):
    ext = path.suffix.lower()
    if ext == ".docx":
        print("DOCX 仅含正文及表格段落，含插入文字，排除删除文字。"
              "不含图片、文本框、修订记录、批注、页眉及页脚。", file=sys.stderr)
        return list(paragraphs(path))
    if ext not in {".txt", ".md", ".srt", ".vtt"}:
        raise ValueError("支持 TXT、MD、DOCX、SRT、VTT")
    text = path.read_text(encoding="utf-8-sig")
    if ext in {".srt", ".vtt"}:
        return list(subtitles(text, ext == ".vtt"))
    return [(f"L{i}", s) for i, s in enumerate(text.splitlines(), 1) if s.strip()]


def changes(old, new):
    before, after = ([text for _, text in rows] for rows in (old, new))
    ops = SequenceMatcher(None, before, after, autojunk=False).get_opcodes()
    # 先固定相同段落，再为重排的原句逐一配对，避免插入一行导致全文误报。
    remaining = defaultdict(deque)
    matched = {}
    for op, a, b, c, d in ops:
        if op == "equal":
            matched.update(zip(range(a, b), range(c, d)))
        else:
            for j in range(c, d):
                remaining[after[j]].append(j)
    moved = {}
    for i, text in enumerate(before):
        if i not in matched and remaining[text]:
            moved[i] = remaining[text].popleft()
    used = set(moved.values())
    for op, a, b, c, d in ops:
        candidates = deque(j for j in range(c, d) if j not in used)
        for i in range(a, b):
            loc, text = old[i]
            if i in matched or i in moved:
                target = new[matched[i] if i in matched else moved[i]][0]
                flags = ["移动"] if i in moved else []
                if "-->" in loc and "-->" in target and loc != target:
                    flags.append("重定时")
                if flags:
                    yield f"{'／'.join(flags)}\t{loc} → {target}\t{text}"
            elif candidates:
                target, revised = new[candidates.popleft()]
                yield f"改写候选\t{loc} → {target}\t{text} → {revised}"
            else:
                yield f"删除\t{loc}\t{text}"
        if op != "equal":
            for j in candidates:
                yield f"新增\t{new[j][0]}\t{new[j][1]}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("index").add_argument("file", type=Path)
    compare = commands.add_parser("diff")
    compare.add_argument("old", type=Path)
    compare.add_argument("new", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "index":
            for loc, text in read(args.file):
                print(loc, text, sep="\t")
        else:
            rows = list(changes(read(args.old), read(args.new)))
            print("仅比较正文。重复句、改写和拆合段需人工复核，不判定审稿结论。")
            print("\n".join(rows) or "未检出正文或时间码变化。")
    except (OSError, ValueError, KeyError, BadZipFile, ET.ParseError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
