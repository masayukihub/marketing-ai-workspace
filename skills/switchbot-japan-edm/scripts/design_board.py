"""Build a private, offline design review board from the existing EDM project schema."""
import argparse
import base64
from datetime import datetime, timezone
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
import sys
import unicodedata

from edm_project import validate_project, snapshot_project

TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "design-board.html"
MODES = {"single": "单封", "segment": "分人群", "series": "系列", "experiment": "单变量对照"}


def e(s):
    if not isinstance(s, str):
        raise ValueError("文案与设计说明必须是字符串")
    return escape(s).replace("\n", "<br>")


def norm(s):
    return re.sub(r'[\W_]+', '', unicodedata.normalize("NFKC", s).lower())


def asset(base, data, key="image"):
    if not data.get(key):
        return ""
    rel = Path(data[key])
    file = (base / rel).resolve()
    if rel.is_absolute() or not file.is_relative_to(base.resolve()) or not file.is_file():
        raise ValueError("素材必须来自项目目录内的本地文件")
    raw = file.read_bytes()
    recorded = data.get(key + "_sha256")
    if recorded is not None and recorded != sha256(raw).hexdigest():
        raise ValueError("图片内容与登记版本不一致，需重新核实")
    types = {b"\x89PNG\r\n\x1a\n": "png", b"\xff\xd8\xff": "jpeg", b"GIF87a": "gif", b"GIF89a": "gif"}
    fmt = next((kind for sig, kind in types.items() if raw.startswith(sig)), "")
    if not fmt:
        raise ValueError("仅支持 PNG、JPEG、GIF 素材")
    alt = data.get("alt" if key == "image" else "brand", "")
    if not alt.strip():
        raise ValueError("图像须附说明，品牌图需填写 brand")
    return (f'<img alt="{e(alt)}" data-sha256="{sha256(raw).hexdigest()}" '
            f'src="data:image/{fmt};base64,{base64.b64encode(raw).decode()}">')


def signature(issue):
    """Only the recommended subject pair, not unused alternatives, is in the comparison."""
    first = issue["subject_options"][0]
    d = issue.get("design", {})
    fields = {"audience": d.get("audience"), "goal": d.get("goal"),
              "channel": issue["channel_scope"], "period": issue.get("period"),
              "subject": first["subject"], "preheader": first["preheader"],
              "order": [m["id"] for m in issue["modules"]]}
    for key in ("label", "logo", "brand", "paper", "accent", "logo_sha256"):
        fields["design." + key] = d.get(key)
    for key in ("product_ids", "offer_ids", "coupon_ids"):
        fields[key] = issue.get(key)
    for m in issue["modules"]:
        k = m["id"] + "."
        for key, val in m.get("copy", {}).items():
            fields[k + key] = val
        for key in ("product_ids", "offer_ids", "coupon_ids", "footer_id", "type"):
            fields[k + key] = m.get(key)
        for key in ("destination", "image", "layout", "alt", "image_sha256", "secondary"):
            fields[k + key] = m.get("design", {}).get(key)
    return fields


def compare(issues, mode, variable):
    warnings = []
    if mode == "single" and len(issues) != 1:
        raise ValueError("多封稿请明确使用 segment、series 或 experiment")
    if mode != "single" and len(issues) < 2:
        raise ValueError("比较需要至少两封邮件")
    if mode == "experiment":
        if len(issues) != 2 or not variable:
            raise ValueError("单变量对照需要两封邮件，并用 --variable 指定比较字段")
        a, b = map(signature, issues)
        changed = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
        if changed != [variable] or variable in ("audience", "period", "channel", "goal"):
            raise ValueError("无法隔离指定变量。实际变化字段 " + ", ".join(changed))
        if not a.get("audience") or not a.get("goal"):
            raise ValueError("先补人群和目标再做对照")
    if mode in ("segment", "series"):
        seen = {}
        for issue in issues:
            mods = issue["modules"]
            hero = next((m for m in mods if m["type"] == "hero"), mods[0])
            proof = next((m for m in mods if m["type"] == "proof"), {})
            if not proof:
                warnings.append(issue["id"] + " 尚未明确第一处证明。")
            key = tuple(norm(m.get("copy", {}).get("headline", "")) for m in (hero, proof))
            if key in seen:
                warnings.append(seen[key] + " / " + issue["id"] + " 的首屏与首证标题相同，请核对是否有独立阅读理由。")
            seen[key] = issue["id"]
    return warnings


def price_lines(m, issue, maps, now, warnings):
    lines = []
    good = {"confirmed", "approved"}
    for oid in m.get("offer_ids", []):
        offer = maps["offers"][oid]
        product = maps["products"][offer["product_id"]]
        period = offer.get("period") or {}
        refs = offer.get("source_ids", [])
        def interval(p):
            if p.get("status") not in good or not p.get("start") or not p.get("end"):
                return None
            return tuple(datetime.fromisoformat(p[k].replace("Z", "+00:00")) for k in ("start", "end"))
        span, window = interval(period), interval(issue.get("period") or {})
        if not (offer.get("status") in good and refs and all(maps["sources"][s]["status"] in good for s in refs)
                and all(maps["sources"][s]["status"] in good for s in product.get("source_ids", []))
                and product.get("source_ids") and offer.get("tax") == "included" and offer.get("price") and span and window
                and span[0] <= window[0] <= now <= window[1] <= span[1]):
            warnings.append(f'{issue["id"]} / {m["id"]} 未展示 {oid} 价格。请核对日期、渠道、价格来源及税。')
            continue
        channel = {"official": "公式サイト", "amazon": "Amazon", "rakuten": "楽天市場"}.get(offer["channel"], offer["channel"])
        end = span[1].astimezone(timezone.utc).isoformat()
        lines.append(f'<div class="price" data-ends="{end}">{e(product["name"])} · {e(channel)}'
                     f'<strong>¥{offer["price"]:,}<small>（税込）</small></strong></div>')
    if m.get("coupon_ids"):
        warnings.append(f'{issue["id"]} / {m["id"]} 请另核券码、渠道与叠加资格。评审板不自动展示券或推算券后价。')
    return "".join(lines)


def render(project, base, mode="single", variable=None, now=None):
    report = validate_project(project)
    if not report["ok"]:
        raise ValueError(json.dumps(report["errors"], ensure_ascii=False))
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("预览时间需带时区")
    snap = snapshot_project(project)["issues"]
    issues = project["issues"]
    maps = {k: {r["id"]: r for r in project[k]} for k in ("sources", "products", "offers", "footers")}
    warnings = compare(issues, mode, variable)
    cards, buttons = [], []
    for idx, issue in enumerate(issues):
        iid = issue["id"]
        design = issue.get("design", {})
        subject = issue["subject_options"][0]
        if not any(m.get("copy", {}).get("cta") and not m.get("design", {}).get("secondary")
                   for m in issue["modules"]):
            warnings.append(iid + " 尚未标出主要行动，请核对本封是否需要入口。")
        if norm(subject["subject"]) == norm(subject["preheader"]):
            warnings.append(iid + " 预览文字重复件名。")
        for field in ("audience", "question", "goal", "direction"):
            if not design.get(field):
                warnings.append(f"{iid} 缺少 {field}。")
        buttons.append(f'<button data-view="{idx}" aria-pressed="false">{e(iid)}</button>')
        summaries = "".join(f'<div><b>{label}</b>{e(design[k])}</div>' for k, label in
                            (("question", "购买疑问"), ("goal", "主要动作"), ("direction", "视觉方向"),
                             ("signal", "验证方法"), ("previous", "原稿"), ("verify", "核对记录"), ("pending", "待确认")) if design.get(k))
        choices = "".join(f'<p lang="ja"><strong>{e(pair["subject"])}</strong><br>{e(pair["preheader"])}</p>'
                          for pair in issue["subject_options"][1:])
        blocks = []
        for m, version in zip(issue["modules"], snap[iid]["modules"]):
            mid, d = m["id"], m.get("design", {})
            layout = d.get("layout", "feature")
            if layout not in ("photo", "feature", "split", "rows", "ink", "paper", "footer"):
                raise ValueError("未知版式 " + str(layout))
            if m.get("footer_id"):
                layout = "footer"
            c = {**maps["footers"].get(m.get("footer_id"), {}).get("copy", {}), **m.get("copy", {})}
            img = asset(base, d)
            if d.get("art") and not img and layout in ("photo", "split"):
                img = '<div class="missing" lang="zh">素材待补 · ' + e(d["art"]) + '</div>'
            if not d.get("task") and layout != "footer":
                warnings.append(f"{iid} / {mid} 缺少模块任务。")
            if c.get("cta") and not d.get("destination"):
                warnings.append(f"{iid} / {mid} 按钮去向待确认。")
            note = " · ".join(e(d[k]) for k in ("task", "art", "mobile", "destination") if d.get(k))
            notes = f'<aside class="plan" lang="zh"><b>{e(mid)}</b>{note}</aside>'
            def field(k, tag):
                return f'<{tag} class="{k}">{e(c[k])}</{tag}>' if c.get(k) else ""
            text = field("kicker","div") + field("headline","h2") + field("body","p")
            for point in c.get("points", []):
                text += f'<div class="point"><strong>{e(point["label"])}</strong><p>{e(point["text"])}</p></div>'
            text += price_lines(m, issue, maps, now, warnings)
            text += field("note","p") + field("cta","span") + field("brand","b") + field("legal","p")
            if d.get("secondary") is True:
                layout += " secondary"
            if m["type"] == "hero":
                layout += " hero"
            blocks.append(f'<section data-module-id="{e(mid)}" data-module-hash="{version["hash"]}">{notes}'
                          f'<div class="part {layout}">{img}<div class="words">{text}</div></div></section>')
        tokens = []
        for token in ("paper", "accent"):
            if token in design:
                if not re.fullmatch("#[0-9A-Fa-f]{6}", design[token]):
                    raise ValueError("品牌色只接受六位十六进制色值")
                tokens.append("--" + token + ":" + design[token])
        style = ";".join(tokens)
        logo = asset(base, design, "logo") or e(design.get("brand", ""))
        cards.append(f'''<article style="{style}" data-index="{idx}" data-issue-id="{e(iid)}">
        <div class="segment"><b>{e(iid)}</b><span>{e(design.get("audience",""))}</span></div>
        <div class="inbox" lang="ja"><strong>{e(subject["subject"])}</strong><p>{e(subject["preheader"])}</p></div>
        <div class="plan context">{summaries}{choices}</div>
        <main lang="ja"><div class="mast">{logo}<small>{e(design.get("label",""))}</small></div>{"".join(blocks)}</main>
        </article>''')
    template = TEMPLATE.read_text(encoding="utf-8")
    values = dict(name=e(project.get("title", project["project_id"])), mode=MODES[mode],
                  revision=str(project["revision"]), cards="".join(cards), controls="".join(buttons),
                  issues="".join(f"<li>{e(w)}</li>" for w in warnings),
                  pending=str(len(report["pending"])), date=now.date().isoformat())
    return re.sub(r"@@(\w+)@@", lambda match: values[match[1]], template), warnings


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("project", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--mode", choices=MODES, default="single")
    ap.add_argument("--variable")
    ap.add_argument("--as-of", type=datetime.fromisoformat)
    args = ap.parse_args()
    try:
        p = json.loads(args.project.read_text(encoding="utf-8-sig"))
        html, warnings = render(p, args.project.parent, args.mode, args.variable, args.as_of)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(html)
        print(json.dumps({"issues": len(p["issues"]), "warnings": warnings, "production_ready": False}, ensure_ascii=False))
    except (KeyError, TypeError, AttributeError, OSError, ValueError) as exc:
        ap.error(str(exc))


if __name__ == "__main__":
    main()
