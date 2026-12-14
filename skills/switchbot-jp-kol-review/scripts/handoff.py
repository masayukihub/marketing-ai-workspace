"""Prepare one review handoff. Read local evidence summaries, print one view, never send."""
import argparse
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

from check_review import COPY, filled, require, validate

GREETINGS = {
    "article": ("原稿をお送りいただき、ありがとうございます。", "記事の掲載、ありがとうございます。"),
    "video": ("動画をお送りいただき、ありがとうございます。", "動画の公開、ありがとうございます。"),
    "post": ("投稿案をお送りいただき、ありがとうございます。", "ご投稿ありがとうございます。"),
    "script": ("台本をお送りいただき、ありがとうございます。", "台本の公開、ありがとうございます。"),
}
FAQ = {
    "bundle": "哪些配件随附，哪些需要另购？",
    "fit": "购买前如何确认适配条件？",
    "setup": "不同安装环境需要哪些配件或步骤？",
    "dependency": "单品、套装及订阅各自支持哪些功能？",
    "measure": "标称参数与实际体验分别采用什么测试条件？",
    "offer": "哪些型号、渠道和时段适用本次优惠？",
    "maintenance": "日常维护需要哪些耗材或操作？",
}
PRIVATE = re.compile(
    r"[@<>]|://|www\.|[a-z0-9-]+\.[a-z]{2,}\b|(?:\d[(). -]*){9,}|"
    r"アクセスキー|社内|非公開|内部|待核|未確認|パスワード|未公开|"
    r"api[_ -]?key|token|prev_access_key|\bbrief\b|https?[:/]",
    re.I,
)


def clean_phrase(line):
    require(filled(line), "对外位置缺少本轮专用日语反馈 ja")
    s = unicodedata.normalize("NFKC", line)
    require(len(s) <= 450 and s.isprintable() and re.search("[ぁ-ん]", s)
            and not PRIVATE.search(s), "日语反馈须为一段短句，请排查链接、联络方式或内部信息")
    return line.strip()


def metadata(data):
    require(isinstance(data, dict), "需要一份 JSON 对象")
    for key in ("version", "case_id"):
        value = data.get(key)
        require(filled(value) and re.fullmatch("[a-zA-Z0-9_-]{1,64}", value), f"{key} 需用非实名代号")
    require(data.get("stage", "draft") in ("draft", "published"), "稿件阶段不明")
    require(filled(data.get("medium", "article")) and data.get("medium", "article") in GREETINGS,
            "稿件媒介不明")


def prior_items(data, prior):
    if prior is None:
        require(not data.get("previous") and not data.get("previous_version"), "二审需同时提供上轮单")
        return {}
    metadata(prior)
    require(data["case_id"] == prior["case_id"], "项目、作者或稿件不一致")
    require(data.get("previous_version") == prior["version"] != data["version"], "需明确上轮及本轮不同版本")
    # Canonical ledgers may omit previous IDs but contain prior revision observations.
    old = prior.get("items")
    require(isinstance(old, list) and all(isinstance(i, dict) for i in old), "缺少上轮明细")
    ids = [i.get("id") for i in old]
    validate({"items": old, "previous": prior.get("previous", ids)})
    if "previous" in data:
        listed = data["previous"]
        require(isinstance(listed, list) and all(map(filled, listed))
                and len(listed) == len(ids) and set(listed) == set(ids), "previous 与上轮原单不一致")
    return {row["id"]: row for row in old}


def coverage(row, before):
    key = row["id"]
    expected = {p["where"].strip() for p in before["points"]} if before else set()
    fixed = {p["where"].strip() for p in before["points"] if p["state"] == "已改"} if before else set()
    matched = set()
    for p in row["points"]:
        old = p.get("from", p["where"])
        require(filled(old), f"{key} 需给原位置")
        old = old.strip()
        if "from" in p or p["state"] == "已改":
            require(old in expected, f"{key} 位置不能对应上轮记录")
        if old in expected:
            require(old not in matched, f"{key} 重复匹配原位置")
            matched.add(old)
            if old in fixed and p["state"] == "仍见" and row.get("to_author"):
                require(filled(row.get("change_basis")), f"{key} 已结位置重新出现，需说明变更依据")
    require(expected == matched, f"{key} 漏核旧位置，缺件须明确标记未核")
    if before and row.get("to_author"):
        closed = all(p["state"] == "已改" for p in before["points"])
        if before["decision"] not in COPY or closed or (
                before["decision"] == "建议补充" and row["decision"] == "请修正"):
            require(filled(row.get("change_basis")), f"{key} 需说明本轮重新提出或升级请求的具体依据")


def prepare(current, prior=None):
    metadata(current)
    old = prior_items(current, prior)
    states = validate({**current, "previous": list(old)})
    numeric = [int(k[1:]) for k in states if re.fullmatch("K[0-9]+", k)]
    require(len(numeric) == len(set(numeric)), "K 编号数值重复")
    maximum = max((int(k[1:]) for k in old if re.fullmatch("K[0-9]+", k)), default=0)
    lines, optional, internal, topics = [], [], [], set()
    for row in current["items"]:
        key, decision = row["id"], row["decision"]
        if key not in old and re.fullmatch("K[0-9]+", key):
            require(int(key[1:]) > maximum, "新增问题需在旧表最大 K 编号后续编")
        coverage(row, old.get(key))
        for p in row["points"]:
            if "ja" in p:
                require(row.get("to_author") and p["state"] == "仍见", f"{key} 非对外位置残留日语请求")
            if row.get("to_author") and p["state"] == "仍见":
                (lines if decision == "请修正" else optional).append(clean_phrase(p.get("ja")))
        topic = row.get("faq_topic")
        if topic is not None:
            require(filled(topic) and topic in FAQ, f"{key} FAQ 分类不在词表内")
            if any(p["state"] != "未核" for p in row["points"]):
                topics.add(topic)
        internal.append({"id": key, "status": states[key], "decision": decision,
                         "new": key not in old, "to_author": row.get("to_author", False),
                         "points": [{"where": p["where"], "state": p["state"], "evidence": p["evidence"]}
                                    for p in row["points"]]})
    author = []
    if lines or optional:
        last = prior or {}
        medium = current.get("medium", last.get("medium", "article"))
        stage = current.get("stage", last.get("stage", "draft"))
        author.append(GREETINGS[medium][int(stage == "published")])
        if len(lines) == 1:
            author.append(lines[0])
        elif lines:
            author.append("以下の点について、修正をお願いいたします。\n" + "\n".join("・" + s for s in lines))
        if optional:
            author.append("もし可能でしたら、こちらもご検討ください。\n" + "\n".join("・" + s for s in optional))
        author.append("よろしくお願いいたします。")
    # Only opaque job codes, fixed labels, counts and prewritten questions leave this context.
    campaign = {"case_id": current["case_id"], "version": current["version"],
                "status_counts": dict(Counter(states.values())),
                "author_issues": sum(i["to_author"] for i in internal),
                "pending_internal": sum(i["decision"] == "品牌内部确认" and i["status"] != "已解决"
                                        for i in internal),
                "required_locations": len(lines), "optional_locations": len(optional),
                "missing_locations": sum(p["state"] == "未核" for i in internal for p in i["points"]),
                "faq_candidates": [FAQ[t] for t in sorted(topics)], "draft_only": True}
    return {"campaign": campaign, "author": "\n\n".join(author),
            "internal": {"summary": campaign, "items": internal}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("current", type=Path)
    parser.add_argument("--prior", type=Path)
    parser.add_argument("--view", choices=["internal", "campaign", "author"], default="internal")
    args = parser.parse_args()
    try:
        current = json.loads(args.current.read_text(encoding="utf-8-sig"))
        prior = json.loads(args.prior.read_text(encoding="utf-8-sig")) if args.prior else None
        require(not args.prior or isinstance(prior, dict), "上轮单格式有误")
        result = prepare(current, prior)[args.view]
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if args.view != "author":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif result:
        print(result)


if __name__ == "__main__":
    main()
