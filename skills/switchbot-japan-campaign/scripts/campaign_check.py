"""Validate a campaign's source ledger and downstream modules without I/O beyond input JSON."""
import argparse
import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

def require(row, fields):
    for key in fields.split():
        if not isinstance(row.get(key), str) or not row[key].strip():
            raise ValueError('缺少 '+key)

def stamp(iso):
    value = datetime.fromisoformat(iso.replace('Z', '+00:00'))
    if value.utcoffset() is None:
        raise ValueError("日期缺少时区")
    return value

def money(raw, currency):
    if currency == "JPY" and (type(raw) is not int or raw <= 0):
        raise ValueError("日元金额须为正整数")
    n = Decimal(str(raw))
    if not n.is_finite() or n < 0 or n != n.quantize(Decimal(1 if currency == 'JPY' else '0.01')):
        raise ValueError("金额或精度无效")
    return n

def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':')).encode()).hexdigest()

def valid_ids(values):
    return (isinstance(values, list)
            and all(isinstance(v, str) and v.strip() and v == v.strip() for v in values)
            and len(values) == len(set(values)))

BASIS_FIELDS = ('regular_price', 'discount_basis', 'discount_source_id')

def inspect(p):
    require(p,'brand project market')
    identity = {k:p[k] for k in ('brand','project','market')}
    def keyed(label):
        rows = p.get(label, [])
        if not isinstance(rows,list):
            raise ValueError(label+' 必须为列表')
        byid={}
        for row in rows:
            require(row,'id')
            if row['id'] in byid:
                raise ValueError(label+' 重复 ID '+row['id'])
            byid[row['id']]=row
        return byid
    sources, products, offers, modules = map(keyed, ('sources','products','offers','modules'))
    if not products or not modules:
        raise ValueError("需至少一项产品和一项交付模块")
    errors=defaultdict(set)
    def check_source(ref, row, field='source'):
        sid=row.get(field)
        src=sources.get(sid)
        if not src or src.get('status')!='approved' or not all(
            isinstance(src.get(key), str) and src[key].strip() for key in ('revision','evidence_ref')
        ) or row.get('status')!='approved':
            errors[ref].add('缺少有效的来源、版本或明确批准')
        if any(k in row and row[k]!=v for k,v in identity.items()) or (
          src and any(k in src and src[k]!=v for k,v in identity.items())):
            errors[ref].add('跨品牌、项目或市场')
    values={}
    scopes=defaultdict(list)
    for pid,r in products.items():
        ref='product/'+pid
        check_source(ref,r)
        if not valid_ids(r.get('approved_claim_ids', [])):
            errors[ref].add('产品主张编号为空、重复或无效')
        try:
            require(r,'sku variant bundle name')
            key=tuple(r[k] for k in ['sku','variant','bundle'])
            if key in values:
                errors[ref].add('重复 SKU/变体/套装，请合并或确认')
                errors[values[key]].add('重复 SKU/变体/套装，请合并或确认')
            values[key]=ref
        except ValueError as exc: errors[ref].add(str(exc))
    intervals={}
    for oid,r in offers.items():
        ref='offer/'+oid
        check_source(ref,r)
        try:
            require(r,'product_id channel currency tax audience start end')
            pid=r['product_id']
            if pid not in products or errors.get('product/'+pid):
                errors[ref].add('产品未确认')
            if r['currency'] not in {'JPY','USD','CNY'} or r['tax'] not in ('included','excluded'):
                raise ValueError('币种或税口径未支持')
            begin,end=stamp(r['start']),stamp(r['end'])
            if end<=begin: raise ValueError('时段倒置或为空')
            intervals[oid]=(begin,end)
            msrp,price=[money(r[k],r['currency']) for k in ('msrp','price')]
            base=msrp
            if any(k in r for k in BASIS_FIELDS):
                if r.get('discount_basis') not in ('msrp','regular_price'):
                    raise ValueError('比较价口径不明确')
                require(r,'discount_source_id')
                check_source(ref,r,'discount_source_id')
                if 'regular_price' in r and not money(r['regular_price'], r['currency']):
                    raise ValueError('通常价无效')
                base=money(r[r['discount_basis']],r['currency'])
            if not msrp or not base or not price or price>base:
                raise ValueError('基准价或促销价无效')
            if 'percent_off' in r:
                pct=Decimal(str(r['percent_off']))
                if not pct.is_finite() or not 0<=pct<=100 or base*(100-pct)!=price*100:
                    errors[ref].add('折扣与金额不完全相等，需核实舍入或口径')
            scope=(pid,r['channel'],r['audience'])
            for other in scopes[scope]:
                left,right=intervals[other]
                if max(begin,left)<min(end,right) and any(
                  offers[other].get(k)!=r.get(k) for k in ('price','msrp','currency','tax','terms','coupon','regular_price','discount_basis')):
                    errors[ref].add('同范围时段冲突 '+other)
                    errors['offer/'+other].add('同范围时段冲突 '+oid)
            scopes[scope].append(oid)
        except (ValueError, KeyError, InvalidOperation) as exc: errors[ref].add(str(exc))
    result={}
    for mid,m in modules.items():
        ref='module/'+mid
        pid,oid=m.get('product_id'),m.get('offer_id')
        pr = products.get(pid, {}) if isinstance(pid, str) else {}
        of = offers.get(oid, {}) if isinstance(oid, str) else {}
        claims=m.get('claim_ids',[])
        approved=pr.get('approved_claim_ids',[])
        used={c:c in approved for c in claims} if valid_ids(claims) and valid_ids(approved) else None
        if not pr or errors.get('product/'+str(pid)):
            errors[ref].add('产品需要确认')
        if any(k in m and m[k]!=v for k,v in identity.items()): errors[ref].add('交付范围不一致')
        try:
            require(m,'medium product_id')
            for k in ('sku','variant','bundle','name'):
                if k in m and m[k]!=pr.get(k): errors[ref].add('与产品不符 '+k)
            if used is None or not all(used.values()):
                errors[ref].add('主张未获批准')
            if oid is not None or any(k in m for k in ('price','percent_off','coupon','terms','msrp',*BASIS_FIELDS)):
                require(m,'offer_id channel audience use_at')
                if not of or errors.get('offer/'+oid): errors[ref].add('优惠需要确认')
                else:
                    for k in ('channel','product_id','audience','tax','currency','price','msrp','percent_off','terms','coupon',*BASIS_FIELDS):
                        if k in m and (m[k] != of.get(k) or (
                                of['currency'] == 'JPY' and k in ('price', 'msrp', 'regular_price')
                                and type(m[k]) is not int)):
                            errors[ref].add('与优惠不符 '+k)
                    start,end=intervals[oid]
                    at=stamp(m['use_at'])
                    if not start<=at<end: errors[ref].add('使用时间不在有效期，预告须单独审核')
                    if 'until' in m and not at<stamp(m['until'])<=end: errors[ref].add('展示时段不匹配')
        except (ValueError,KeyError) as exc: errors[ref].add(str(exc))
        evidence=[sources.get(v.get('source')) for v in (pr,of) if v]
        if 'discount_source_id' in of:
            evidence.append(sources.get(of['discount_source_id']))
        # Preserve all product fields except unrelated approvals, including source revisions.
        relevant=dict(pr, approved_claim_ids=used)
        result[mid]=dict(state='NEED_CONFIRMATION' if errors.get(ref) else 'CONSISTENT',
                        digest=fingerprint([identity,m,relevant,of,evidence]))
    return dict(scope=identity,modules=result,issues={k:sorted(v) for k,v in sorted(errors.items()) if v},
                synthetic=p.get('synthetic') is True,publish_authorized=False)

def compare(data, old=None):
    report=inspect(data)
    if old is not None:
        previous=inspect(old)
        if previous['scope']!=report['scope'] or previous['synthetic']!=report['synthetic']: raise ValueError('跨项目比较被拦截')
        a,b=previous['modules'],report['modules']
        report['impact']={'new':sorted(b.keys()-a.keys()),'removed':sorted(a.keys()-b.keys()),
                          'recheck':sorted(k for k in a.keys()&b.keys() if a[k]!=b[k])}
    return report


def check_label(value):
    """Reject malformed labels before passing them to another task."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Invalid handoff label")
    label = unicodedata.normalize("NFKC", value)
    if (not re.fullmatch(r"[\w .+&!()/・,\-]{1,160}", label)
            or re.search(r"//|\.[a-zA-Z]{2,}(?:\b|$)|\b(?:bearer|token|password|secret)\s", label, re.I)):
        raise ValueError("Use a short internal label without links or contact details")


def handoff(data, report, old=None):
    """Group only the necessary module references. Never relay source data or grant access."""
    for value in report["scope"].values():
        check_label(value)
    for ref in report["issues"]:
        check_label(ref.split("/", 1)[1])
    impact = report.get("impact")
    selected = None if impact is None else set(impact["new"] + impact["recheck"])
    groups = defaultdict(list)
    for module in data["modules"]:
        mid = module["id"]
        status = report["modules"][mid]
        blocked = status["state"] != "CONSISTENT"
        if selected is not None and mid not in selected and not blocked:
            continue
        check_label(module.get("medium"))
        item = {}
        for key in ("id", "product_id", "offer_id"):
            value = module.get(key)
            if isinstance(value, str) and value.strip():
                check_label(value)
                item[key] = value
        if valid_ids(module.get("claim_ids")):
            for claim in module["claim_ids"]:
                check_label(claim)
            item["claim_ids"] = module["claim_ids"]
        item["action"] = "confirm" if blocked else "review"
        item["digest"] = status["digest"]
        groups[module["medium"]].append(item)
    # A reused ID moving channels also needs checking at its former placement.
    current = {m["id"]:m["medium"] for m in data["modules"]}
    for m in (old or {}).get("modules", []):
        if current.get(m["id"]) != m["medium"]:
            check_label(m["id"])
            check_label(m.get("medium"))
            groups[m["medium"]].append({"id": m["id"], "action": "check_previous_location"})
    return dict(scope=report["scope"], synthetic=report["synthetic"],
                by_medium=dict(groups), unresolved_refs=sorted(report["issues"]),
                publish_authorized=False, can_write=False)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('current',type=Path)
    ap.add_argument('--previous',type=Path)
    ap.add_argument('--handoff',action='store_true',help='只列本轮待核模块的引用，不含原始证据')
    args=ap.parse_args()
    try:
        data=json.loads(args.current.read_text(encoding='utf8'))
        old=json.loads(args.previous.read_text(encoding='utf8')) if args.previous else None
        res=compare(data,old)
        view=handoff(data,res,old) if args.handoff else res
    except (OSError,AttributeError,TypeError,ValueError,KeyError) as exc:
        ap.error(str(exc))
    print(json.dumps(view,ensure_ascii=False,indent=2))
    raise SystemExit(1 if res['issues'] else 0)
