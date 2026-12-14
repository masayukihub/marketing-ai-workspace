"""Read-only, exact-SKU cross-product review for a normalized single-store export."""
import argparse
from collections import defaultdict
import csv
from decimal import Decimal
import itertools
import json
import re
import sys

FIELDS = ("brand", "currency", "status", "handle", "title", "variant", "sku", "price")


def audit(rows, brand, currency):
    if not brand.strip() or not re.fullmatch("[A-Z]{3}", currency):
        raise ValueError("需提供明确品牌和三位大写币种")
    items, titles, pairs = defaultdict(list), {}, {}
    exclusions, shared, conflicts = [], [], []
    total = active = 0
    for i, row in enumerate(rows, 1):
        total += 1
        if any(not isinstance(row.get(k), str) for k in FIELDS) or None in row:
            raise ValueError(f"第 {i} 条记录列缺失或类型错误")
        if row["brand"] != brand or row["currency"] != currency:
            raise ValueError(f"第 {i} 条记录品牌或币种不匹配，停止整批审计")
        status = row["status"].strip().upper()
        if status not in ("ACTIVE", "DRAFT", "ARCHIVED", "UNLISTED"):
            raise ValueError(f"第 {i} 条商品状态不明确")
        if status != "ACTIVE":
            continue
        active += 1
        handle, title, variant = (row[k].strip() for k in ("handle", "title", "variant"))
        sku, amount = row["sku"], row["price"].strip()
        if not handle or not title or not variant or not sku.strip():
            exclusions.append({"row": i, "reason": "missing_identity"})
            continue
        if titles.setdefault(handle, title) != title:
            raise ValueError(f"第 {i} 条记录同一 handle 的商品名冲突")
        if not re.fullmatch(r"[0-9]{1,18}(?:[.][0-9]{1,6})?", amount):
            exclusions.append({"row": i, "reason": "invalid_price"})
            continue
        items[sku].append({"handle": handle, "variant": variant, "price": amount})
    if not total:
        raise ValueError("空导出无法判断覆盖范围")
    for sku, entries in sorted(items.items()):
        handles = sorted({x["handle"] for x in entries})
        if len(handles) < 2:
            continue
        different = len({Decimal(x["price"]) for x in entries}) > 1
        same_name = len({titles[h] for h in handles}) == 1
        shared.append(dict(sku=sku, same_title=same_name, different_price=different, handles=handles))
        if not different:
            continue
        conflicts.append(dict(sku=sku, entries=entries))
        for a, b in itertools.combinations(handles, 2):
            values = {Decimal(x["price"]) for x in entries if x["handle"] in (a, b)}
            if len(values) > 1:
                pair = pairs.setdefault((a, b), dict(handles=[a, b], same_title=titles[a] == titles[b], skus=[]))
                pair["skus"].append(sku)
    affected = {e["handle"] for c in conflicts for e in c["entries"]}
    stats = dict(rows=total, active_rows=active, excluded_active=len(exclusions), distinct_skus=len(items),
                 shared_skus=len(shared), different_price_skus=len(conflicts),
                 different_price_same_title=sum(r["same_title"] and r["different_price"] for r in shared),
                 different_price_different_titles=sum(not r["same_title"] and r["different_price"] for r in shared),
                 affected_products=len(affected), review_pairs=len(pairs))
    return dict(brand=brand, currency=currency, status="ACTIVE", coverage=stats,
                review_pairs=[pairs[k] for k in sorted(pairs)], conflicts=conflicts,
                shared=shared, excluded=exclusions, internal_only=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path")
    parser.add_argument("--brand", required=True)
    parser.add_argument("--currency", required=True)
    args = parser.parse_args()
    try:
        with open(args.csv_path, newline="", encoding="utf-8-sig") as stream:
            reader = csv.DictReader(stream)
            fields = reader.fieldnames or []
            if len(set(fields)) != len(fields) or not set(FIELDS) <= set(fields):
                raise ValueError("列缺失或重复")
            out = audit(reader, args.brand, args.currency)
    except (ValueError, OSError, csv.Error) as err:
        parser.error(str(err))
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return int(bool(out["excluded"] or out["conflicts"] or not out["coverage"]["active_rows"]))


if __name__ == "__main__":
    sys.exit(main())
