"""Check the handoff, one JSON record per issue and one observation per location."""
import argparse
import json
from pathlib import Path

DECISIONS = {"请修正", "建议补充", "品牌内部确认", "保留作者表达"}
COPY = {"请修正", "建议补充"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def filled(value):
    return isinstance(value, str) and value.strip() != ""


def validate(data):
    require(isinstance(data, dict), "需要一份 JSON 对象")
    old = data.get("previous", [])
    rows = data.get("items")
    require(isinstance(old, list) and all(map(filled, old)) and len(set(old)) == len(old),
            "previous 需要无重复的原编号列表")
    require(isinstance(rows, list), "缺少 items 数组")
    seen = {}
    for item in rows:
        require(isinstance(item, dict), "每项需为对象")
        key = item.get("id")
        require(filled(key) and key == key.strip() and key not in seen, f"无效或重复编号 {key}")
        decision = item.get("decision")
        require(filled(decision) and decision in DECISIONS, f"{key} 判断不明")
        points = item.get("points")
        require(isinstance(points, list) and points, f"{key} 缺少位置")
        states, places = set(), set()
        for point in points:
            require(isinstance(point, dict), f"{key} 位置格式不正确")
            location, state = point.get("where"), point.get("state")
            require(filled(location) and location.strip() not in places, f"{key} 位置空白或重复")
            require(filled(point.get("evidence")), f"{key} {location} 缺依据或缺件说明")
            require(state in ("已改", "仍见", "未核"), f"{key} {location} 缺状态")
            states.add(state)
            places.add(location.strip())
        if "已改" in states:
            status = "已解决" if len(states) == 1 else "部分解决"
        elif "仍见" in states:
            status = {"请修正": "待修改", "建议补充": "仍可选"}.get(decision, decision)
        else:
            status = "无法核验"
        if key not in old and "已改" in states:
            raise ValueError(f"{key} 未列入上轮单，不能标已改")
        if key not in old and "仍见" in states:
            status = decision
        require(type(item.get("to_author", False)) is bool, f"{key} to_author 需要布尔值")
        if item.get("to_author", False):
            require(decision in COPY and "仍见" in states,
                    f"{key} 暂不应写入作者请求")
            require(filled(item.get("action")), f"{key} 缺具体改法")
        if decision == "请修正" and "仍见" in states:
            require(filled(item.get("basis")), f"{key} 请补可复核的文内对照或独立依据")
        seen[key] = status
    missing = [key for key in old if key not in seen]
    require(not missing, "漏核旧编号 " + "、".join(missing))
    return seen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    try:
        data = json.loads(args.file.read_text(encoding="utf-8-sig"))
        result = validate(data)
        for item in data["items"]:
            key = item["id"]
            label = "有作者请求" if item.get("to_author") else "仅对内"
            print(key, result[key], label, item["decision"], sep="\t")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
