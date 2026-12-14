"""Read-only comparison of referenced JP EDM prices with a campaign ledger."""
import argparse
import json
import re
from datetime import datetime, timedelta
from pathlib import Path


def present(value):
    return isinstance(value, str) and bool(value.strip())


def index(rows):
    if not isinstance(rows, list):
        raise ValueError("需要列表")
    result = {}
    for row in rows:
        if not isinstance(row, dict) or not present(row.get("id")) or row["id"] in result:
            raise ValueError("记录需有唯一的非空 id")
        result[row["id"]] = row
    return result


def ids(row, key):
    values = row.get(key, [])
    if not isinstance(values, list) or not all(map(present, values)) or len(set(values)) != len(values):
        raise ValueError(key + " 需要不重复的 ID 列表")
    return values


def instant(raw):
    if present(raw) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])", raw):
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            pass
    return None


def compare(ledger, project):
    findings = []
    scope = {k: ledger.get(k) for k in ("project", "brand", "market")}
    synthetic = ledger.get("synthetic", False)
    if (not all(map(present, scope.values())) or scope["market"] != "JP"
            or scope["project"] != project.get("project_id")
            or any(scope[k] != project.get(k) for k in ("brand", "market"))
            or type(synthetic) is not bool or synthetic is not project.get("synthetic_example", False)):
        findings.append({"path": "$", "issues": ["项目、品牌、JP 市场或合成标记缺失或冲突"]})

    products, offers, sources, modules = (index(ledger[k]) for k in ("products", "offers", "sources", "modules"))
    items, prices, evidence, issues = (index(project[k]) for k in ("products", "offers", "sources", "issues"))

    def check(issue, block, oid):
        problems = []
        price = prices.get(oid, {})
        link = price.get("campaign_offer_id")
        offer = offers.get(link, {})
        if not offer:
            return ["EDM 报价或 campaign_offer_id 无映射"]
        product = products.get(offer.get("product_id"), {})
        item = items.get(price.get("product_id"), {})
        if not product or not item or price.get("product_id") not in ids(block, "product_ids"):
            problems.append("产品引用缺失或不匹配")
        for k in ("sku", "variant", "bundle"):
            if not present(product.get(k)) or product[k] != item.get(k):
                problems.append(k + " 缺失或冲突")

        def check_scope(row):
            if any(row.get(k, v) != v for k, v in scope.items()) or row.get("project_id", scope["project"]) != scope["project"]:
                problems.append("记录跨项目、品牌或市场")

        for row in (offer, product):
            src = sources.get(row.get("source"), {})
            check_scope(row)
            check_scope(src)
            if (row.get("status") != "approved" or src.get("status") != "approved"
                    or not all(present(src.get(k)) for k in ("revision", "evidence_ref"))):
                problems.append("活动产品、报价或来源版本与批准待核")
        for row in (item, price, issue, block):
            check_scope(row)
            if row is issue or row is block:
                if "source_ids" not in row:
                    continue
            refs = ids(row, "source_ids")
            if not refs:
                problems.append("EDM 来源待核")
            for ref in refs:
                src = evidence.get(ref, {})
                check_scope(src)
                if (src.get("status") != "approved" or not present(src.get("approval_ref"))
                        or not any(present(src.get(k)) for k in ("file", "url"))):
                    problems.append("EDM 来源或批准记录待核")
        period = price.get("period") or {}
        if (price.get("status") != "approved" or period.get("status") not in ("confirmed", "approved")
                or price.get("reference_channel") not in (None, price.get("channel"))):
            problems.append("EDM 报价或时段待核")
        channel, audience = offer.get("channel"), offer.get("audience")
        if (not present(channel) or channel != price.get("channel") or channel not in ids(issue, "channel_scope")
                or ("channel_scope" in block and channel not in ids(block, "channel_scope"))):
            problems.append("channel 缺失或冲突")
        targets = ids(issue, "audience_ids")
        if (not present(audience) or ids(price, "audience_ids") != [audience] or not targets
                or (audience != "*" and targets != [audience])):
            problems.append("audience 缺失或冲突")
        if not (offer.get("currency") == price.get("currency") == "JPY"):
            problems.append("币种需为 JPY")
        if not (offer.get("tax") == price.get("tax") == "included"):
            problems.append("tax 税口径冲突或税込金额待核")
        amounts = ["msrp", "price"]
        if any("regular_price" in side for side in (price, offer)) or "regular_price" in (
                price.get("discount_basis"), offer.get("discount_basis")):
            amounts.append("regular_price")
        for k in amounts:
            value = offer.get(k)
            if type(value) is not int or value <= 0 or type(price.get(k)) is not int or value != price[k]:
                problems.append(k + " 缺失、精度错误或冲突")
        if any(k in side for side in (price, offer) for k in ("regular_price", "discount_basis", "discount_source_id")):
            basis = offer.get("discount_basis")
            if basis not in ("regular_price", "msrp") or basis != price.get("discount_basis"):
                problems.append("discount_basis 比较价口径缺失或冲突")
            elif (type(offer.get(basis)) is int and type(offer.get("price")) is int
                  and offer[basis] < offer["price"]):
                problems.append("活动价高于指定比较价")
            # Source identifiers are local to each table, like product identifiers.
            sid = offer.get("discount_source_id")
            src = sources.get(sid, {}) if present(sid) else {}
            check_scope(src)
            if src.get("status") != "approved" or not all(present(src.get(k)) for k in ("revision", "evidence_ref")):
                problems.append("活动 discount_source_id 来源版本与批准待核")
            if price.get("discount_source_id") not in ids(price, "source_ids"):
                problems.append("EDM discount_source_id 须关联本报价来源")
        matches = [m for m in modules.values() if m.get("medium") == "EDM" and m.get("offer_id") == link]
        if not matches:
            problems.append("活动中没有引用该报价的 EDM 模块")
        for module in matches:
            check_scope(module)
            for k in ("product_id", "channel", "audience", "currency", "tax", "msrp", "price",
                      "regular_price", "discount_basis", "discount_source_id"):
                if (k in module or k in ("product_id", "channel", "audience")) and (
                        module.get(k) != offer.get(k) or (k in amounts and type(module.get(k)) is not int)):
                    problems.append("活动模块 " + module["id"] + " 冲突 " + k)

        start, end = instant(offer.get("start")), instant(offer.get("end"))
        first, last = instant(period.get("start")), instant(period.get("end"))
        sent = instant(issue.get("send_at"))
        if not all((start, end, first, last, sent)):
            problems.append("起止与 send_at 需明确时区并精确到整秒")
        else:
            if start >= end or first != start or end - last != timedelta(seconds=1):
                problems.append("时段冲突，活动 end 排他，EDM period.end 包含末秒")
            if sent >= end or sent > last:
                problems.append("发送时已过期")
            elif block.get("timing", issue.get("timing", "live")) != "live":
                problems.append("预告或未知发送模式须单独复核")
            elif sent < start or sent < first:
                problems.append("发送时尚未生效")
        return sorted(set(problems))

    count = 0
    for iid, issue in issues.items():
        blocks = [("header", issue)] + [("modules/" + mid, row) for mid, row in index(issue["modules"]).items()]
        for location, block in blocks:
            for oid in ids(block, "offer_ids"):
                count += 1
                problems = check(issue, block, oid)
                if problems:
                    findings.append({"path": f"{iid}/{location}/{oid}", "issues": problems})
    if not count:
        findings.append({"path": "$", "issues": ["无已声明的 EDM 报价引用可核对"]})
    return dict(status="NEED_CONFIRMATION" if findings else "CONSISTENT", references=count,
                findings=findings, synthetic=synthetic, production_ready=False, publish_authorized=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    parser.add_argument("project", type=Path)
    args = parser.parse_args()
    try:
        report = compare(*(json.loads(p.read_text(encoding="utf-8")) for p in (args.ledger, args.project)))
    except (OSError, ValueError, TypeError, AttributeError, KeyError, OverflowError) as exc:
        parser.error("输入无效 " + str(exc))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(1 if report["findings"] else 0)
