#!/usr/bin/env python3
"""Prepare one read-only, ID-bound batch of review proposals for edm_project.py."""
import argparse
import json
import re
from pathlib import Path


def required(row, field):
    value=row.get(field)
    if not isinstance(value,str) or not value.strip():
        raise ValueError(f"字段 {field} 需要非空文本")
    return value


def sha(value):
    if not isinstance(value,str) or not re.fullmatch(r"[a-f0-9]{64}",value):
        raise ValueError("缺少有效的 SHA-256")
    return value


def handoff(snapshot, notes):
    if not isinstance(snapshot,dict) or not isinstance(notes,dict):
        raise ValueError("需要项目快照及审稿单")
    batch={"project_id":required(snapshot,"project_id"),"revision":snapshot["revision"]}
    if type(batch["revision"]) is not int or batch["revision"]<0 or type(notes.get("revision")) is not int:
        raise ValueError("版本必须为非负整数")
    if any(notes.get(k)!=v for k,v in batch.items()):
        raise ValueError("项目或版本不一致，请回到实际审稿版本")
    if not isinstance(notes.get("comments"),list) or not notes["comments"]:
        raise ValueError("缺少可交接的修改建议")
    seen=set()
    out=[]
    for row in notes["comments"]:
        entry={k:required(row,k) for k in ("id","issue_id","module_id","kind")}
        if entry["id"] in seen: raise ValueError("编号重复，多位置请加后缀")
        seen.add(entry["id"])
        issue=snapshot["issues"].get(entry["issue_id"])
        if not issue: raise ValueError("找不到邮件")
        ref=[m for m in issue["modules"] if m["id"]==entry["module_id"]]
        if len(ref)!=1: raise ValueError("无法唯一定位模块")
        expected=sha(ref[0]["hash"])
        if row.get("module_hash",expected)!=expected:
            raise ValueError("模块已变化，不能替换旧版指纹")
        entry["module_hash"]=expected
        if entry["kind"]=="text":
            for k in ("field","before","after"): entry[k]=required(row,k)
            if entry["before"]==entry["after"]: raise ValueError("建议文案与原句相同")
        elif entry["kind"]=="image":
            entry["image_sha256"]=sha(row["image_sha256"])
            entry["content"]=required(row,"content")
        else: raise ValueError("只交接 text 或 image")
        if "content" in row: entry["content"]=required(row,"content")
        out.append(entry)
    return dict(batch,comments=out)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("snapshot",type=Path)
    cli.add_argument("notes",type=Path)
    args=cli.parse_args()
    try:
        result=handoff(*(json.loads(f.read_text(encoding="utf-8")) for f in (args.snapshot,args.notes)))
    except (OSError,KeyError,AttributeError,TypeError,ValueError) as exc:
        message=str(exc) if type(exc) is ValueError else "输入无法读取或格式错误"
        print(json.dumps({"error":message},ensure_ascii=False))
        return 1
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
