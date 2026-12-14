#!/usr/bin/env python3
"""Portable EDM dependency checks. No network, approval, publishing or sending."""
from __future__ import annotations
import argparse
import hashlib
import json
import sys
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

NOTICE = "仅检查所列数据与文件；不代表内容真实性、浏览器/邮件客户端 QA 或人工批准。不会发送、发布或写入线上数据库。"
COLLECTIONS = ("products", "offers", "coupons", "footers", "issues", "sources")
STATUSES = {"draft", "tentative", "confirmed", "approved"}

class ProjectError(ValueError):
    pass

def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

def discount_rate(msrp, price):
    """First argument is the selected comparison price. Keep the old keyword for callers."""
    if type(msrp) is not int or type(price) is not int or msrp <= 0 or price <= 0 or price > msrp:
        raise ProjectError("折扣需要有效 JPY 正整数比较价和活动价。")
    return (Decimal(msrp - price) * 100 / Decimal(msrp)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

def _validate_project(p):
    errors, pending = [], []
    def err(path, msg): errors.append({"path": path, "message": msg})
    def wait(path, msg): pending.append({"path": path, "message": msg})
    def source_refs(row, path):
        refs = row.get("source_ids", [])
        if not isinstance(refs, list) or any(not isinstance(i, str) for i in refs):
            err(path + ".source_ids", "必须为来源 ID 列表"); return
        if not refs: wait(path + ".source_ids", "缺少可追溯来源")
        for sid in refs:
            if sid not in maps["sources"]: err(path + ".source_ids", "未知来源：" + sid)
            else:
                evidence_status=maps["sources"][sid].get("status")
                needs_approval=row.get("status") == "approved" and evidence_status != "approved"
                needs_confirmation=row.get("status") == "confirmed" and evidence_status not in ("confirmed","approved")
                if needs_approval or needs_confirmation:
                    wait(path + ".source_ids", "事实状态高于所引用的来源证据，待确认：" + sid)
    def eligibility(item, path):
        value=item.get("audience_ids")
        if value is None: return None
        if (not isinstance(value,list) or not value or
                any(not isinstance(k,str) or not k.strip() for k in value) or
                len(set(value)) != len(value) or ("*" in value and len(value)>1)):
            err(path+".audience_ids","需要明确、非重复的受众分群 ID 或单独的 *")
            return None
        return set(value)

    def delivery_time(issue, path):
        raw=issue.get("send_at")
        if raw is None:
            wait(path+".send_at","未指定带时区的计划发送时刻，不能确认即时可用性")
            return None
        try:
            value=datetime.fromisoformat(raw.replace("Z","+00:00"))
            if value.tzinfo is None: raise ValueError()
            return value
        except (TypeError,AttributeError,ValueError):
            err(path+".send_at","需要带时区的 ISO 发送时刻")
            return None

    def interval(item):
        try:
            dates=tuple(datetime.fromisoformat(item["period"][k].replace("Z","+00:00"))
                        for k in ("start","end"))
            if all(t.tzinfo is not None for t in dates): return dates
        except (AttributeError,KeyError,TypeError,ValueError):
            pass  # period() records invalid/missing values
        return None

    def check_offer(issue, item, path, ident, sent, mode, targets):
        audience=eligibility(item,path+"."+ident)
        if audience is not None and "*" not in audience:
            if targets is None: wait(path,"缺少邮件受众，无法核对资格："+ident)
            elif not targets.issubset(audience): err(path,"群体超出优惠适用范围："+ident)
        elif audience is None and ("audience" in item or "channel_scope" in item):
            wait(path,"资格缺少可核验的分群 ID："+ident)
        window=interval(issue)
        valid=interval(item)
        if not valid: return
        start,end=valid
        if sent is not None:
            if mode=="advance":
                if sent>=start: err(path,"预告需要早于开始时刻："+ident)
                else: wait(path,"预告须人工核对起始时间，不能使用即时优惠承诺："+ident)
            elif not start<=sent<=end:
                err(path,"发送时该优惠或券不可用："+ident)
        if window:
            if max(window[0],start)>min(window[1],end):
                err(path,"邮件期间与优惠/券期间不相交："+ident)
            elif window[0]<start or window[1]>end:
                wait(path,"仅部分时段有效，单独标明适用期间并复核："+ident)
    def scope(row, path):
        value = row.get("channel_scope")
        if not isinstance(value, list) or not value or any(not isinstance(x, str) or not x.strip() for x in value):
            err(path + ".channel_scope", "需要非空渠道列表"); return []
        if len(set(value)) != len(value): err(path + ".channel_scope", "渠道重复")
        return value
    def period(row, path):
        value = row.get("period")
        if value is None: wait(path + ".period", "活动有效期待确认"); return
        if not isinstance(value, dict): err(path + ".period", "必须是对象"); return
        dates=[]
        for name in ("start", "end"):
            date = value.get(name)
            if date is None: wait(path + ".period." + name, "时间待确认"); dates.append(None); continue
            if not isinstance(date, str): err(path + ".period." + name, "必须为含时区的 ISO 时间"); dates.append(None); continue
            try:
                parsed=datetime.fromisoformat(date.replace("Z", "+00:00"))
                if parsed.tzinfo is None: raise ValueError()
                dates.append(parsed)
            except ValueError: err(path + ".period." + name, "必须为含时区的 ISO 时间"); dates.append(None)
        if all(dates) and dates[0] > dates[1]: err(path + ".period", "开始时间晚于结束时间")
        if value.get("status") not in STATUSES: err(path + ".period.status", "无效状态")
        elif value.get("status") not in ("confirmed", "approved"): wait(path + ".period.status", "暂定时间不能作为已批准的截止时间")
    def refs(row, name, target, path):
        ids=row.get(name, [])
        if not isinstance(ids, list) or any(not isinstance(v,str) for v in ids):
            err(path+"."+name,"必须是 ID 列表"); return []
        if len(set(ids)) != len(ids): err(path+"."+name,"重复 ID")
        for ident in ids:
            if ident not in maps[target]: err(path+"."+name,"未知 ID："+ident)
        return ids
    if not isinstance(p, dict):
        return {"ok":False,"status":"invalid","errors":[{"path":"$","message":"项目必须是 JSON 对象"}],"pending":[],"production_ready":False,"notice":NOTICE}
    if p.get("schema_version") != 1 or type(p.get("schema_version")) is not int: err("schema_version", "必须为整数 1")
    if not isinstance(p.get("project_id"), str) or not p.get("project_id", "").strip(): err("project_id", "需要稳定项目 ID")
    if type(p.get("revision")) is not int or p.get("revision", -1) < 0: err("revision", "需要非负整数版本")
    maps={}
    for name in COLLECTIONS:
        rows=p.get(name)
        maps[name]={}
        if not isinstance(rows,list): err(name,"必须是列表"); continue
        for idx,row in enumerate(rows):
            path=f"{name}[{idx}]"
            if not isinstance(row,dict): err(path,"必须是对象"); continue
            ident=row.get("id")
            if not isinstance(ident,str) or not ident.strip(): err(path+".id","需要稳定非空 ID"); continue
            if ident in maps[name]: err(path+".id","重复 ID："+ident); continue
            maps[name][ident]=row
    for ident,row in maps["sources"].items():
        path="sources."+ident
        if not any(isinstance(row.get(k),str) and row[k].strip() for k in ("url","file")): err(path,"来源需要 url 或 file")
        if row.get("status") not in STATUSES: err(path+".status","无效来源状态")
        if row.get("status") == "approved" and (not isinstance(row.get("approval_ref"),str) or not row["approval_ref"].strip()): wait(path+".approval_ref","approved 标签不能代替具名人工批准记录")
    for ident,row in maps["products"].items():
        path="products."+ident
        for name in ("name","model","color","bundle"):
            if not isinstance(row.get(name),str) or not row.get(name,"").strip(): err(path+"."+name,"型号、颜色、套装需明确；不适用可写 none")
        source_refs(row,path)
    discounts={}
    for ident,row in maps["offers"].items():
        path="offers."+ident
        before=(len(errors),len(pending))
        if not isinstance(row.get("product_id"),str) or row["product_id"] not in maps["products"]: err(path+".product_id","未知产品")
        if not isinstance(row.get("channel"),str) or not row.get("channel","").strip(): err(path+".channel","渠道不能为空")
        if row.get("currency") != "JPY": err(path+".currency","本工具仅支持 JPY")
        if row.get("tax") not in ("included","excluded","unknown"): err(path+".tax","必须为 included/excluded/unknown")
        elif row.get("tax") != "included": wait(path+".tax","需要确认税込展示金额")
        legacy=not any(k in row for k in ("regular_price","discount_basis","discount_source_id"))
        basis="msrp" if legacy else row.get("discount_basis")
        for name in ("msrp","price","regular_price"):
            if name=="regular_price" and name not in row and basis!=name: continue
            v=row.get(name)
            if v is None: wait(path+"."+name,"缺价；不得用 0 代替未知数")
            elif type(v) is not int or v <= 0: err(path+"."+name,"需要大于 0 的 JPY 整数；未知填 null")
        if row.get("status") not in STATUSES: err(path+".status","无效价格状态")
        elif row.get("status") not in ("confirmed","approved"): wait(path+".status","草稿价格待确认")
        reference_channel=row.get("reference_channel")
        if reference_channel is not None:
            if not isinstance(reference_channel,str) or not reference_channel.strip(): err(path+".reference_channel","参考渠道必须为非空字符串")
            elif reference_channel != row.get("channel"):
                if row.get("status") in ("confirmed","approved"): err(path+".status","跨渠道参考价不能标为 confirmed/approved；需该渠道正式价格证据")
                wait(path+".reference_channel","跨渠道借用价只可用作内部占位，需本渠道确认")
        source_refs(row,path); period(row,path)
        claim=row.get("discount_percent")
        if legacy:
            if claim is not None:
                wait(path+".discount_basis","旧版仅核算 MSRP 差额，标示折扣须另核比较价及来源")
        else:
            if basis not in ("regular_price","msrp"):
                wait(path+".discount_basis","须明确标示比较价为 regular_price 或 msrp")
                continue
            sid=row.get("discount_source_id")
            src=maps["sources"].get(sid,{}) if isinstance(sid,str) else {}
            if (not src or not isinstance(row.get("source_ids"),list) or sid not in row["source_ids"]
                    or src.get("status") not in ("confirmed","approved")
                    or not any(isinstance(src.get(k),str) and src[k].strip() for k in ("file","url"))
                    or (src.get("status")=="approved" and
                        (not isinstance(src.get("approval_ref"),str) or not src["approval_ref"].strip()))):
                wait(path+".discount_source_id","标示比较价缺少本报价已核实且可追溯的来源")
            if before!=(len(errors),len(pending)): continue
        base,price=row.get(basis),row.get("price")
        if type(base) is not int or type(price) is not int or min(base,price)<=0:
            if claim is not None: wait(path+".discount_percent","缺少价格，无法核验折扣率")
            continue
        if price>base:
            err(path+".price","活动价高于指定比较价")
            continue
        saving=base-price
        if claim is not None:
            try:
                actual=Decimal(str(claim))
                if not actual.is_finite() or not 0<=actual<=100 or actual*base>saving*100:
                    err(path+".discount_percent","标称折扣率高于实际折扣，或无效")
                    continue
            except (InvalidOperation, ValueError):
                err(path+".discount_percent","无效折扣率")
                continue
        discounts[ident]={"rate_percent":str(discount_rate(base,price)),"display_percent":saving*100//base,
                          "saving_jpy":saving,"discount_basis":basis,"legacy_arithmetic_only":legacy}
    for ident,row in maps["coupons"].items():
        path="coupons."+ident
        scope(row,path); refs(row,"product_ids","products",path); source_refs(row,path); period(row,path)
        if "all_products" in row and type(row["all_products"]) is not bool: err(path+".all_products","需要布尔值")
        if row.get("all_products") is True and row.get("product_ids"): err(path,"全品券不可同时限定产品")
        if row.get("all_products") is not True and not row.get("product_ids"): err(path,"需要明确适用产品或 all_products=true")
        if not isinstance(row.get("code"),str) or not row.get("code","").strip(): wait(path+".code","优惠码待确认，不得虚构")
        amount=row.get("amount_jpy")
        if amount is None: wait(path+".amount_jpy","优惠金额待确认")
        elif type(amount) is not int or amount <= 0: err(path+".amount_jpy","需要正 JPY 整数")
        if row.get("stacking") not in ("allowed","not_allowed","unknown"): err(path+".stacking","必须为 allowed/not_allowed/unknown")
        elif row.get("stacking") == "unknown": wait(path+".stacking","叠加规则未确认，不计算券后价")
        if not isinstance(row.get("audience"),str) or not row.get("audience","").strip(): wait(path+".audience","适用用户待确认")
        if row.get("status") not in STATUSES: err(path+".status","无效优惠状态")
        elif row.get("status") not in ("confirmed","approved"): wait(path+".status","优惠条件待确认")
    for ident,row in maps["footers"].items(): source_refs(row,"footers."+ident)
    def validate_content_refs(m,mp,row,channels,sent,targets):
        mode=m.get("timing",row.get("timing","live"))
        if mode not in ("live","advance"): err(mp+".timing","仅支持 live 或 advance")
        if m is not row and "channel_scope" in m:
            local=scope(m,mp)
            if not set(local).issubset(channels): err(mp+".channel_scope","模块超出本封渠道")
            channels=local

        products=refs(m,"product_ids","products",mp)
        offers=refs(m,"offer_ids","offers",mp)
        coupons=refs(m,"coupon_ids","coupons",mp)
        if not isinstance(m.get("copy",{}),dict): err(mp+".copy","文案必须是对象")
        if "source_ids" in m: source_refs(m,mp)
        for oid in offers:
            offer=maps["offers"].get(oid)
            if not offer: continue
            if offer.get("channel") not in channels: err(mp+".offer_ids","优惠渠道不属于本封邮件："+oid)
            if offer.get("product_id") not in products: err(mp+".offer_ids","优惠产品未列入模块 product_ids："+oid)
            check_offer(row,offer,mp+".offer_ids",oid,sent,mode,targets)
        for cid in coupons:
            coupon=maps["coupons"].get(cid)
            if not coupon: continue
            cscope=coupon.get("channel_scope",[])
            if isinstance(cscope,list) and not set(cscope).intersection(channels): err(mp+".coupon_ids","券渠道与邮件不匹配："+cid)
            offered_channels={maps["offers"][oid].get("channel") for oid in offers if oid in maps["offers"] and isinstance(maps["offers"][oid].get("channel"),str)}
            if offered_channels and isinstance(cscope,list) and not set(cscope).intersection(offered_channels): err(mp+".coupon_ids","券与本模块所有报价渠道均不匹配："+cid)
            if isinstance(cscope,list) and not set(offered_channels or channels).issubset(cscope):
                wait(mp+".coupon_ids","券仅适用于部分渠道，需拆成单渠道模块或明确标注："+cid)
            check_offer(row,coupon,mp+".coupon_ids",cid,sent,mode,targets)
            if coupon.get("all_products") is not True and not products:
                wait(mp+".coupon_ids","限定券须核对实际展示产品："+cid)
            if not coupon.get("all_products") and isinstance(coupon.get("product_ids"),list) and not set(products).issubset(set(coupon["product_ids"])): err(mp+".coupon_ids","模块产品不在券适用范围："+cid)
    if not maps["issues"]: err("issues","至少需要一封邮件")
    for ident,row in maps["issues"].items():
        path="issues."+ident
        channels=scope(row,path); period(row,path)
        sent=delivery_time(row,path)
        targets=eligibility(row,path)
        window=interval(row)
        if sent is not None and window:
            if sent>window[1]: err(path+".send_at","发送时邮件活动已结束")
            if sent<window[0] and row.get("timing","live")!="advance":
                err(path+".send_at","发送早于活动，须明确预告及起始时间")
        validate_content_refs(row,path,row,channels,sent,targets)
        subjects=row.get("subject_options")
        if not isinstance(subjects,list) or not subjects: err(path+".subject_options","需要标题与预览文字列表")
        else:
            if len(subjects) != 3: wait(path+".subject_options","完整制作通常提供 3 组选项")
            for s in subjects:
                if not isinstance(s,dict) or not all(isinstance(s.get(k),str) and s[k].strip() for k in ("subject","preheader")): err(path+".subject_options","每组需要 subject 和 preheader")
        modules=row.get("modules")
        if not isinstance(modules,list) or not modules: err(path+".modules","需要有序模块列表"); continue
        seen=set(); footer_seen=False
        for idx,m in enumerate(modules):
            mp=f"{path}.modules[{idx}]"
            if not isinstance(m,dict): err(mp,"模块必须是对象"); continue
            mid=m.get("id")
            if not isinstance(mid,str) or not mid.strip(): err(mp+".id","需要稳定 ID"); continue
            if mid in seen: err(mp+".id","同篇模块 ID 重复")
            seen.add(mid)
            if not isinstance(m.get("type"),str): err(mp+".type","需要模块类型")
            validate_content_refs(m,mp,row,channels,sent,targets)
            fid=m.get("footer_id")
            if fid is not None:
                if not isinstance(fid,str) or fid not in maps["footers"]: err(mp+".footer_id","未知 footer")
                if idx != len(modules)-1: err(mp+".footer_id","共用 footer 必须是最后模块")
                footer_seen=True
        if not footer_seen: err(path+".modules","缺少末尾共用 footer 模块")
    return {"ok":not errors,"status":"invalid" if errors else "needs_confirmation" if pending else "data_checks_passed","errors":errors,"pending":pending,"discounts":discounts,"production_ready":False,"notice":NOTICE}

def validate_project(p):
    """Invalid JSON shapes produce an invalid report, never an accidental pass."""
    try:
        return _validate_project(p)
    except (TypeError, ValueError, KeyError, IndexError, OverflowError) as exc:
        return {"ok":False,"status":"invalid","errors":[{"path":"$","message":"无效字段结构："+str(exc)}],"pending":[],"production_ready":False,"notice":NOTICE}

def require_valid(p):
    report=validate_project(p)
    if not report["ok"]: raise ProjectError(json.dumps(report,ensure_ascii=False))
    return {name:{r["id"]:r for r in p[name]} for name in COLLECTIONS}

def snapshot_project(p):
    maps=require_valid(p)
    def dependencies(module):
        deps={"module":module}
        referenced=[]
        for attr,collection in (("product_ids","products"),("offer_ids","offers"),("coupon_ids","coupons")):
            values=[maps[collection][k] for k in module.get(attr,[])]
            deps[collection]=values; referenced.extend(values)
        fid=module.get("footer_id")
        if fid: deps["footer"]=maps["footers"][fid]; referenced.append(deps["footer"])
        sourceids=set(module.get("source_ids",[]))
        for value in referenced: sourceids.update(value.get("source_ids",[]))
        deps["sources"]=[maps["sources"][k] for k in sorted(sourceids) if k in maps["sources"]]
        return deps
    issues={}
    for issue in p["issues"]:
        settings={k:issue[k] for k in ("channel_scope","send_at","timing","audience_ids","period") if k in issue}
        modules=[{"id":m["id"],"hash":digest({"data":dependencies(m),"settings":settings})} for m in issue["modules"]]
        header={k:v for k,v in issue.items() if k != "modules"}
        header_hash=digest(dependencies(header))
        subject_hash=digest(dependencies({k:v for k,v in issue.items() if k in ("subject_options","product_ids","offer_ids","coupon_ids","source_ids") or k in settings}))
        artifact_hash=digest({"header":header_hash,"modules":modules})
        issues[issue["id"]]={"header_hash":header_hash,"subject_hash":subject_hash,"module_order":[m["id"] for m in modules],"modules":modules,"artifact_hash":artifact_hash}
    return {"schema_version":1,"project_id":p["project_id"],"revision":p["revision"],"issues":issues,"notice":NOTICE}

def impact_projects(old,new):
    a,b=snapshot_project(old),snapshot_project(new)
    if a["project_id"] != b["project_id"]: raise ProjectError("不能比较不同 project_id")
    changes=[]
    for iid in sorted(set(a["issues"]) | set(b["issues"])):
        x,y=a["issues"].get(iid),b["issues"].get(iid)
        if x == y: continue
        if x is None or y is None:
            changes.append({"issue_id":iid,"change":"added" if x is None else "deleted","html":"create" if x is None else "retire","ai_full_email":"create" if x is None else "retire"}); continue
        xm={m["id"]:m["hash"] for m in x["modules"]}; ym={m["id"]:m["hash"] for m in y["modules"]}
        modules=[{"module_id":mid,"change":"added" if mid not in xm else "deleted" if mid not in ym else "changed"} for mid in dict.fromkeys(x["module_order"]+y["module_order"]) if xm.get(mid) != ym.get(mid)]
        changes.append({"issue_id":iid,"change":"modified","modules":modules,"module_order_changed":x["module_order"] != y["module_order"],"subject_changed":x["subject_hash"] != y["subject_hash"],"issue_settings_changed":x["header_hash"] != y["header_hash"],"html":"update","ai_full_email":"stale_requires_refresh"})
    return {"project_id":a["project_id"],"from_revision":a["revision"],"to_revision":b["revision"],"changes":changes,"approval_changed":False,"notice":NOTICE}

def audit_visuals(project,manifest,base_dir="."):
    snap=snapshot_project(project)
    if not isinstance(manifest,dict) or manifest.get("schema_version") != 1 or type(manifest.get("schema_version")) is not int or not isinstance(manifest.get("entries"),list): raise ProjectError("视觉 manifest 需要 schema_version=1 和 entries 列表")
    results=[]; seen=set(); base=Path(base_dir).resolve()
    try:
        from PIL import Image
    except ImportError: Image=None
    for idx,entry in enumerate(manifest["entries"]):
        errors=[]; not_checked=[]
        if not isinstance(entry,dict): results.append({"index":idx,"ok":False,"errors":["条目不是对象"]}); continue
        iid=entry.get("issue_id"); kind=entry.get("kind")
        issue=snap["issues"].get(iid) if isinstance(iid,str) else None
        if not issue: errors.append("未知邮件")
        if kind not in ("ai_full_email","html_render"): errors.append("kind 必须区分 ai_full_email 与 html_render")
        signature=(iid,kind) if isinstance(iid,str) and isinstance(kind,str) else None
        if signature in seen: errors.append("同篇同类视觉重复")
        if signature: seen.add(signature)
        if issue:
            if entry.get("module_ids") != issue["module_order"]: errors.append("未按顺序覆盖整封全部模块（含 footer）；首屏图不能标为全篇")
            if entry.get("input_hash") != issue["artifact_hash"]: errors.append("依赖 hash 已过期或缺失")
        files=entry.get("files")
        covered=[]
        if not isinstance(files,list) or not files: errors.append("没有真实图像文件"); files=[]
        checked=[]
        for f in files:
            if not isinstance(f,dict): errors.append("文件项不是对象"); continue
            mids=f.get("module_ids")
            if not isinstance(mids,list) or any(not isinstance(m,str) for m in mids): errors.append("文件缺少有序模块 ID 列表")
            else: covered.extend(mids)
            name=f.get("path")
            if not isinstance(name,str) or not name.strip(): errors.append("缺少文件路径"); continue
            path=(base/name).resolve()
            if not path.is_relative_to(base) or Path(name).is_absolute(): errors.append("文件必须是 manifest 目录内的相对路径"); continue
            if not path.is_file(): errors.append("文件不存在："+name); continue
            actual=hashlib.sha256(path.read_bytes()).hexdigest()
            if f.get("sha256") != actual: errors.append("文件 hash 不匹配："+name)
            if Image is None: not_checked.append("未安装 Pillow，真实栅格内容及尺寸未检查："+name); continue
            try:
                with Image.open(path) as im:
                    size=im.size; im.verify()
                if not all(type(f.get(k)) is int and f[k] > 0 for k in ("width","height")) or list(size) != [f.get("width"),f.get("height")]: errors.append("文件尺寸不匹配："+name)
                checked.append({"path":name,"sha256":actual,"width":size[0],"height":size[1]})
            except (OSError,ValueError,Image.DecompressionBombError): errors.append("不可读取的栅格图："+name)
        if issue and covered != issue["module_order"]: errors.append("分段图片模块覆盖不完整、重复或顺序错误")
        passed=not errors and not not_checked
        results.append({"issue_id":iid,"kind":kind,"ok":passed,"status":"file_and_coverage_checks_passed" if passed else "not_checked" if not errors else "invalid","errors":errors,"not_checked":not_checked,"files_checked":checked})
    missing=[iid for iid in snap["issues"] if (iid,"ai_full_email") not in seen]
    return {"ok":bool(results) and all(r["ok"] for r in results) and not missing,"entries":results,"missing_ai_full_email":missing,"semantic_visual_review":"not_checked","browser_client_qa":"not_checked","production_ready":False,"notice":NOTICE}

def review_plan(project,review,manifest=None):
    maps=require_valid(project); snap=snapshot_project(project)
    if not isinstance(review,dict) or not isinstance(review.get("comments"),list): raise ProjectError("评审输入需要 comments 列表")
    if review.get("project_id",project["project_id"]) != project["project_id"]: raise ProjectError("评审项目不一致")
    if "revision" in review and (type(review["revision"]) is not int or review["revision"]!=project["revision"]): raise ProjectError("旧单请先核对原版再复审")
    images={}
    if isinstance(manifest,dict):
        for entry in manifest.get("entries",[]):
            if not isinstance(entry,dict) or entry.get("input_hash") != snap["issues"].get(entry.get("issue_id"),{}).get("artifact_hash"): continue
            for f in entry.get("files",[]):
                if not isinstance(f,dict) or not isinstance(f.get("sha256"),str): continue
                for mid in f.get("module_ids",[]):
                    images.setdefault((entry["issue_id"],mid),set()).add(f["sha256"])
    plans=[]
    ids=[c.get("id",str(i)) for i,c in enumerate(review["comments"]) if isinstance(c,dict)]
    if any(not isinstance(k,str) or not k.strip() for k in ids) or len(set(ids))!=len(ids):
        raise ProjectError("意见编号需非空且唯一，多位置分别加后缀")
    for idx,c in enumerate(review["comments"]):
        reasons=[]
        if not isinstance(c,dict): plans.append({"index":idx,"status":"blocked","reasons":["评论不是对象"]}); continue
        iid=c.get("issue_id"); mid=c.get("module_id"); kind=c.get("kind")
        issue=maps["issues"].get(iid) if isinstance(iid,str) else None
        module=next((m for m in issue["modules"] if m["id"]==mid),None) if issue else None
        if module is None: reasons.append("邮件或模块已删除/无法定位")
        if kind not in ("text","image"): reasons.append("kind 必须为 text 或 image")
        if module:
            expected=next(m["hash"] for m in snap["issues"][iid]["modules"] if m["id"]==mid)
            if c.get("module_hash") != expected: reasons.append("模块版本已变更或缺少版本依据，需重新定位")
        if kind=="text" and module:
            field=c.get("field")
            current=module.get("copy",{}).get(field) if isinstance(field,str) else None
            if not isinstance(current,str) or not isinstance(c.get("before"),str) or c["before"] != current: reasons.append("原文 before 已过期或不是可编辑文案字段")
            if not isinstance(c.get("after"),str) or not c.get("after","").strip(): reasons.append("缺少建议文案")
        if kind=="image":
            if not isinstance(c.get("image_sha256"),str) or c.get("image_sha256") not in images.get((iid,mid),set()): reasons.append("图片 hash 无法对应当前 manifest；需重新定位")
        plans.append({"comment_id":c.get("id",str(idx)),"issue_id":iid,"module_id":mid,"kind":kind,"status":"blocked" if reasons else "ready_for_human_review","reasons":reasons,"action":"review_copy_then_update_html_and_mark_visual_stale" if kind=="text" else "review_direction_then_redraw_affected_panel","requested_before":c.get("before"),"proposed_after":c.get("after"),"content":c.get("content"),"approval_changed":False})
    return {"ok":bool(plans) and all(p["status"] == "ready_for_human_review" for p in plans),"project_id":project["project_id"],"revision":project["revision"],"plans":plans,"applied":False,"approval_changed":False,"claims_review":"required_for_any_new_fact","image_bytes_verified":False,"notice":NOTICE}

def recheck(old,new,review,manifest=None):
    """Re-locate every old item. A text match is evidence, never a resolution."""
    change=impact_projects(old,new)
    plan=review_plan(old,review,manifest)
    current=require_valid(new)
    snap=snapshot_project(new)
    checks=[]
    for idx,comment in enumerate(review["comments"]):
        item=plan["plans"][idx]
        iid,mid=item.get("issue_id"),item.get("module_id")
        out={"comment_id":item.get("comment_id",str(idx)), "issue_id":iid,
             "module_id":mid,"resolved":False}
        checks.append(out)
        if item["status"]=="blocked":
            out.update(result="invalid_baseline",reasons=item["reasons"])
            continue
        issue=current["issues"].get(iid,{})
        module=next((m for m in issue.get("modules",[]) if m["id"]==mid),None)
        if not module:
            out.update(result="missing_location")
            continue
        digest_now=next(m["hash"] for m in snap["issues"][iid]["modules"] if m["id"]==mid)
        out.update(module_hash=digest_now, module_changed=digest_now!=comment["module_hash"])
        if item["kind"]=="image":
            out.update(result="inspect_new_visual")
            continue
        value=module.get("copy",{}).get(comment["field"])
        if not isinstance(value,str): status="missing_location"
        elif value==comment["before"]: status="original_text_remains"
        elif value==comment["after"]: status="replacement_found"
        else: status="alternative_text"
        out.update(result=status)
    return {"project_id":old["project_id"],"from_revision":old["revision"],
            "to_revision":new["revision"],"changes":change["changes"],"checks":checks,
            "ok":bool(checks) and all(c["result"] not in ("invalid_baseline","missing_location") for c in checks),
            "manual_review_required":True,"approval_changed":False,"production_ready":False,"notice":NOTICE}

def read_json(path):
    try: return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError,UnicodeError,json.JSONDecodeError) as exc: raise ProjectError(f"无法读取 JSON {path}: {exc}") from exc

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command",required=True)
    for name in ("validate","snapshot"):
        cmd=sub.add_parser(name); cmd.add_argument("project")
    cmd=sub.add_parser("impact"); cmd.add_argument("old"); cmd.add_argument("new")
    cmd=sub.add_parser("audit-visuals"); cmd.add_argument("project"); cmd.add_argument("manifest")
    cmd=sub.add_parser("review-plan"); cmd.add_argument("project"); cmd.add_argument("review"); cmd.add_argument("--manifest")
    cmd=sub.add_parser("recheck"); cmd.add_argument("old"); cmd.add_argument("new"); cmd.add_argument("review"); cmd.add_argument("--manifest")
    args=parser.parse_args(argv)
    try:
        if args.command=="validate": result=validate_project(read_json(args.project))
        elif args.command=="snapshot": result=snapshot_project(read_json(args.project))
        elif args.command=="impact": result=impact_projects(read_json(args.old),read_json(args.new))
        elif args.command=="audit-visuals": result=audit_visuals(read_json(args.project),read_json(args.manifest),Path(args.manifest).parent)
        elif args.command=="recheck": result=recheck(read_json(args.old),read_json(args.new),read_json(args.review),read_json(args.manifest) if args.manifest else None)
        else: result=review_plan(read_json(args.project),read_json(args.review),read_json(args.manifest) if args.manifest else None)
        print(json.dumps(result,ensure_ascii=False,indent=2)); return 0 if result.get("ok",True) else 1
    except (ProjectError,TypeError,ValueError,KeyError,IndexError,OSError,OverflowError) as exc:
        print(json.dumps({"ok":False,"status":"invalid","error":str(exc),"notice":NOTICE},ensure_ascii=False,indent=2)); return 2

if __name__=="__main__":
    sys.exit(main())
