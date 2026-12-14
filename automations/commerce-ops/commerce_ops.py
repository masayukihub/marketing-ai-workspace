"""Read-only catalog diff, static storefront audit and segmented performance brief."""
import argparse
import csv
import hashlib
import json
import re
import sys
from collections import defaultdict
from datetime import date
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit, unquote


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_rows(path, required, brand, declared=None):
    require(brand and (declared is None or brand == declared), "声明的品牌不一致")
    with open(path, encoding="utf-8-sig", newline="") as fp:
        reader = csv.DictReader(fp)
        header = reader.fieldnames or []
        require(len(header) == len(set(header)) and set(required) <= set(header),
                f"表头重复或缺列，必需列为 {', '.join(required)}")
        require("Brand" in header or declared == brand, "缺 Brand 列，先明确确认该文件所属品牌")
        for row in reader:
            require(None not in row and None not in row.values(), f"第 {reader.line_num} 行列数不符")
            clean = {k: v.strip() for k, v in row.items()}
            require(clean.get("Brand", declared) == brand, f"第 {reader.line_num} 行品牌缺失或不符")
            yield clean


def number(value):
    require(re.fullmatch(r"[0-9]{1,18}(?:[.][0-9]{1,6})?", value), "金额格式错误")
    return Decimal(value)


def image_token(url, issues):
    if not url:
        return None
    try:
        parts = urlsplit(url)
        valid = parts.scheme == "https" and parts.hostname and not parts.username and not parts.password
    except ValueError:
        valid = False
    if not valid or any(c.isspace() for c in url):
        issues.add("invalid_image_url")
    return hashlib.sha256(url.encode()).hexdigest()


PRODUCT_HEADER = ["Handle", "Title", "Variant SKU", "Variant Price", "Image Src"]


def product(rows, issues, threshold, currency):
    titles = {row["Title"] for row in rows if row["Title"]}
    if len(titles) != 1:
        issues.add("title_missing_or_conflicting")
    title = min(titles, default="")
    variants, images, option_keys, positions, names = {}, {}, set(), set(), []
    for i in range(1, 4):
        choices = {r.get(f"Option{i} Name") for r in rows if r.get(f"Option{i} Name")}
        if len(choices) > 1:
            issues.add("option_name_conflict")
        names.append(min(choices, default=""))
    sku_keys = set()
    for row in rows:
        if row.get("Currency") and row["Currency"] != currency:
            issues.add("currency_mismatch")
        src = image_token(row["Image Src"], issues)
        if src:
            pos = row.get("Image Position", "") or str(len(images) + 1)
            if not re.fullmatch("[1-9][0-9]{0,5}", pos) or pos in positions:
                issues.add("invalid_or_duplicate_position")
            if src in images:
                issues.add("duplicate_image")
            images[src] = pos
            positions.add(pos)
        sku = row["Variant SKU"]
        values = tuple(row.get(f"Option{i} Value", "") for i in range(1, 4))
        if not (sku or row["Variant Price"] or any(values) or row.get("Variant Image")) and src:
            continue  # Extra Shopify gallery row.
        if not sku:
            issues.add("missing_sku")
            continue
        if sku.casefold() in sku_keys:
            issues.add("duplicate_sku")
        sku_keys.add(sku.casefold())
        if values in option_keys:
            issues.add("duplicate_or_missing_options")
        option_keys.add(values)
        try:
            price = number(row["Variant Price"])
            if price <= 0 or (threshold is not None and price <= threshold):
                issues.add("price_out_of_range")
            compare = number(row["Variant Compare At Price"]) if row.get("Variant Compare At Price") else None
            if compare is not None and compare <= price:
                issues.add("compare_at_price_not_higher")
        except ValueError:
            issues.add("invalid_price")
            continue
        variants[sku] = dict(price=price, compare_at=compare, options=values,
                             variant_image=image_token(row.get("Variant Image"), issues))
    if not variants:
        issues.add("no_valid_variants")
    if not images:
        issues.add("no_gallery_image")
    return dict(title=title, names=names, images=images, variants=variants)


def catalog(current, candidate, brand, currency, current_brand=None, candidate_brand=None,
            minimum=None, preferred_source=None):
    require(re.fullmatch("[A-Z]{3}", currency), "货币请用三位大写代码")
    threshold = number(minimum) if minimum is not None else None
    issues, owners, signatures = defaultdict(set), defaultdict(set), defaultdict(set)

    def load(path, declared, new):
        groups, result = defaultdict(lambda: defaultdict(list)), {}
        for r in read_rows(path, PRODUCT_HEADER, brand, declared):
            handle = r["Handle"]
            require(handle and "/" not in handle and not any(c.isspace() for c in handle), "Handle 缺失或无效")
            groups[handle][r.get("Source", "")].append(r)
        require(groups or not new, "候选清单为空")
        for handle, choices in groups.items():
            errors = set()
            if len(choices) > 1:
                if not new or not preferred_source or preferred_source not in choices or "" in choices:
                    issues[handle].add("source_conflict")
                    continue
                # Never borrow prices or images from another source.
                sku_sets = {frozenset(r["Variant SKU"] for r in rs if r["Variant SKU"]) for rs in choices.values()}
                if len(sku_sets) != 1:
                    issues[handle].add("source_variant_conflict")
                    continue
            selected = preferred_source if len(choices) > 1 else next(iter(choices))
            item = product(choices[selected], errors, threshold if new else None, currency)
            issues[handle].update(("candidate_" if new else "current_") + e for e in errors)
            for row in choices[selected]:
                if row["Variant SKU"]:
                    owners[row["Variant SKU"].casefold()].add(handle)
            if item["title"] and item["images"]:
                signatures[item["title"].casefold(), frozenset(item["images"])].add(handle)
            result[handle] = item
        return groups, result

    before, old = load(current, current_brand, False)
    after, new = load(candidate, candidate_brand, True)
    for table, label in [(owners, "sku_on_multiple_handles"), (signatures, "possible_duplicate_product")]:
        for handles in table.values():
            if len(handles) > 1:
                for handle in handles:
                    issues[handle].add(label)
    changes, unchanged = [], 0
    for handle, item in sorted(new.items()):
        previous = old.get(handle, {})
        ov, nv = previous.get("variants", {}), item["variants"]
        if ov.keys() - nv.keys():
            issues[handle].add("existing_variants_omitted")
        if issues[handle]:
            continue
        fields = [k for k in ("title", "names", "images") if previous.get(k) != item[k]]
        gallery = None
        if "images" in fields:
            prior, target = previous.get("images", {}), item["images"]
            gallery = dict(added=sorted(target.keys()-prior.keys()), omitted=sorted(prior.keys()-target.keys()),
                           reordered=sorted(k for k in prior.keys() & target.keys() if prior[k] != target[k]))
        variants = []
        for sku, attrs in sorted(nv.items()):
            delta = {k: {"from": ov.get(sku, {}).get(k), "to": val}
                     for k, val in attrs.items() if sku not in ov or ov[sku][k] != val}
            if delta:
                variants.append(dict(sku=sku, action="update" if sku in ov else "add", differences=delta))
        if fields or variants:
            changes.append(dict(handle=handle, action="update" if previous else "add",
                                source=preferred_source if len(after[handle]) > 1 else next(iter(after[handle])),
                                fields=fields, gallery=gallery, variants=variants))
        else:
            unchanged += 1
    return dict(brand=brand, currency=currency, candidates=changes, unchanged=unchanged,
                outside_candidate_scope=len(before.keys() - after.keys()),
                review={k: sorted(v) for k, v in sorted(issues.items()) if v},
                limits="仅核对清单中指定字段和图片地址。缺席商品不删除，候选需人工审核。")


class Markup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.variant_ids, self.anchors = [], set(), set()
        self.selector = False

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag in ("a", "img"):
            self.links.append((tag, a.get("href" if tag == "a" else "src", ""), self.getpos()[0]))
        if a.get("id"):
            self.anchors.add(a["id"])
        if tag == "select":
            self.selector = a.get("name") == "id"
        if (tag == "option" and self.selector) or (tag == "input" and a.get("name") == "id"):
            if a.get("value"):
                self.variant_ids.add(a["value"])
        if a.get("data-variant-id"):
            self.variant_ids.add(a["data-variant-id"])

    def handle_endtag(self, tag):
        if tag == "select":
            self.selector = False


def pages(root, expected=None):
    root = Path(root).resolve(strict=True)
    require(root.is_dir(), "需指定已脱敏的单站导出目录")
    wanted = json.loads(Path(expected).read_text(encoding="utf8")) if expected else {}
    require(isinstance(wanted, dict) and all(isinstance(v, list) and v and all(isinstance(i, str) and i for i in v)
                                              for v in wanted.values()), "预期变体表应为页面到非空 ID 字符串数组的映射")
    found, problems, external = {}, [], 0
    for p in sorted(root.rglob("*.html")):
        if p.is_symlink() or not p.is_file() or not p.resolve().is_relative_to(root):
            continue
        doc = Markup()
        doc.feed(p.read_text(encoding="utf-8-sig"))
        doc.close()
        found[p.relative_to(root).as_posix()] = doc
    require(found, "无可检查的 HTML 文件")
    for name, doc in found.items():
        for tag, raw, line in doc.links:
            link = raw.strip()
            problem = None
            if not link or link == "#":
                problem = "empty_reference"
            else:
                try:
                    target = urlsplit(urljoin("https://export.invalid/" + name, link))
                    if target.scheme not in ("http", "https", "tel", "mailto") or (
                            tag == "img" and target.scheme in ("tel", "mailto")):
                        problem = "unsupported_reference"
                    elif target.netloc != "export.invalid":
                        external += 1
                    else:
                        path = (root / unquote(target.path).lstrip("/")).resolve()
                        options = [path] if tag == "img" else [path, path / "index.html", Path(str(path)+".html")]
                        safe = [p for p in options if p.resolve().is_relative_to(root) and p.is_file()]
                        if not safe:
                            problem = "missing_target"
                        elif target.fragment and tag == "a":
                            page = found.get(safe[0].relative_to(root).as_posix())
                            if page and unquote(target.fragment) not in page.anchors:
                                problem = "missing_anchor"
                except (ValueError, OSError, RuntimeError):
                    problem = "invalid_reference"
            if problem:
                problems.append(dict(page=name, line=line, tag=tag, reason=problem))
    for name, ids in wanted.items():
        actual = found[name].variant_ids if name in found else set()
        if set(ids) != actual:
            problems.append(dict(page=name, reason="variant_mismatch", missing=sorted(set(ids)-actual),
                                 unexpected=sorted(actual-set(ids))))
    return dict(html=len(found), external_unverified=external, variant_pages_expected=len(wanted),
                review=problems, limits="仅本地静态引用与指定页面的变体 ID。未测网络、脚本、渲染、库存或下单。")


SEGMENT = ["Channel", "Campaign", "Creative", "Audience", "Definition", "Attribution", "Currency"]
METRICS = ["Delivered", "Views", "Opens", "Clicks", "Orders", "Revenue", "Spend"]


def performance(row):
    require(row["Channel"] in ("EDM", "KOL") and re.fullmatch("[A-Z]{3}", row["Currency"]),
            "检查渠道和货币")
    start, end = (date.fromisoformat(row[k]) for k in ("Start", "End"))
    require(start <= end, "起止时间倒置")
    counts = {}
    for k in METRICS:
        value = row.get(k, "")
        if value:
            if k not in ("Revenue", "Spend"):
                require(value.isdigit(), "计数需为整数")
            counts[k] = number(value)
    edm = row["Channel"] == "EDM"
    denominator = "Delivered" if edm else "Views"
    require(counts.get(denominator, 0) > 0, f"{denominator} 缺失或为零")
    require("Views" not in counts if edm else not ({"Delivered", "Opens"} & counts.keys()), "混用分母")
    if edm:
        require(max(counts.get("Opens", 0), counts.get("Clicks", 0)) <= counts["Delivered"],
                "唯一打开或点击人数超过送达数")
    rates = {}
    for name, numerator, base in [
        ("unique_open_per_delivery", "Opens", "Delivered"),
        ("unique_click_per_delivery" if edm else "click_per_view", "Clicks", denominator),
        ("reported_orders_per_click", "Orders", "Clicks"),
        ("reported_revenue_per_spend", "Revenue", "Spend"),
    ]:
        if numerator in counts and counts.get(base, 0) > 0:
            rates[name] = round(float(counts[numerator] / counts[base]), 6)
    return start, end, counts, rates


def brief(metrics, brand):
    groups = defaultdict(dict)
    risks, results, actions = [], [], []
    for i, row in enumerate(read_rows(metrics, SEGMENT + ["Role", "Start", "End"], brand), 2):
        key = tuple(row[k] for k in SEGMENT)
        require(all(key), f"记录 {i} 缺少分组口径")
        role = row["Role"]
        require(role in ("baseline", "current"), "Role 必须为 baseline 或 current")
        if role in groups[key]:
            groups[key][role] = None
            risks.append(dict(row=i, reason="同组同周期角色重复，整组暂不比较"))
            continue
        try:
            groups[key][role] = performance(row)
        except ValueError as exc:
            groups[key][role] = None
            risks.append(dict(row=i, reason="检查日期与字段，" + str(exc)))
    require(groups, "无可分析的记录")
    for key, rows in sorted(groups.items()):
        if None in rows.values():
            continue
        scope = dict(zip(SEGMENT, key))
        result = dict(scope=scope, periods={role: dict(start=s, end=e, counts=c, rates=r)
                                           for role, (s, e, c, r) in rows.items()})
        results.append(result)
        if len(rows) != 2:
            risks.append(dict(scope=scope, reason="缺同口径对照，保留单期读数"))
            continue
        if any(v.casefold() in {"unknown", "tbd", "n/a", "?", "未确认", "未知", "-"} for v in key):
            risks.append(dict(scope=scope, reason="分组或归因条件待确认，保留单期读数"))
            continue
        s0, e0, _, base = rows["baseline"]
        s1, e1, _, current = rows["current"]
        if not (s1 > e0 and e0 - s0 == e1 - s1):
            risks.append(dict(scope=scope, reason="日期重叠、顺序或周期长度不符"))
            continue
        shared = sorted(base.keys() & current.keys())
        delta = {k: round(current[k] - base[k], 6) for k in shared}
        result["ratio_delta"] = delta
        if not shared or current.keys() != base.keys():
            risks.append(dict(scope=scope, reason="部分指标无法比较，检查漏报或零分母"))
        if delta.get("reported_orders_per_click", 0) < 0:
            suggestion = "复核归因窗口和落地页中的价格、资格及库存。"
        elif any(v < 0 and "click_per" in k for k, v in delta.items()):
            suggestion = "检查首屏与行动按钮，安排同受众单变量对照。" if key[0] == "EDM" else "复核内容场景、观看定义和追踪链接。"
        elif delta.get("unique_open_per_delivery", 0) < 0:
            suggestion = "核实送达质量与打开统计定义，再测试件名。"
        elif delta.get("reported_revenue_per_spend", 0) < 0:
            suggestion = "拆看成本与归因口径，暂缓预算推断。"
        else:
            continue
        actions.append(dict(scope=scope, hypothesis_to_check=suggestion))
    return dict(brand=brand, observations=results, review=risks, next_checks=actions[:3],
                remaining_checks=len(actions[3:]), limits="只展示同组观测差异，无显著性或因果判断，不跨渠道汇总，不据此自动调预算。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    c = commands.add_parser("catalog")
    c.add_argument("current")
    c.add_argument("candidate")
    c.add_argument("--brand", required=True)
    c.add_argument("--currency", required=True)
    for flag in ("--current-brand", "--candidate-brand", "--minimum", "--preferred-source"):
        c.add_argument(flag)
    c.set_defaults(run=catalog)
    p = commands.add_parser("pages")
    p.add_argument("root")
    p.add_argument("--expected")
    p.set_defaults(run=pages)
    b = commands.add_parser("brief")
    b.add_argument("metrics")
    b.add_argument("--brand", required=True)
    b.set_defaults(run=brief)
    args = vars(parser.parse_args())
    try:
        out = args.pop("run")(**args)
    except (ValueError, OSError, csv.Error) as exc:
        parser.error(str(exc))
    print(json.dumps({"internal_only": True, **out}, ensure_ascii=False, default=str, indent=2))
    return 1 if out["review"] else 0


if __name__ == "__main__":
    sys.exit(main())
