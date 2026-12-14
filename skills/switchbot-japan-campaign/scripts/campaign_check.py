"""Validate a campaign's source ledger and downstream modules without I/O beyond input JSON."""
import argparse
import hashlib
import json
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
    n = Decimal(str(raw))
    if not n.is_finite() or n < 0 or n != n.quantize(Decimal(1 if currency == 'JPY' else '0.01')):
        raise ValueError("金额或精度无效")
    return n

def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':')).encode()).hexdigest()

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
    def check_source(ref, row):
        sid=row.get('source')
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
            if not msrp or not price or price>msrp:
                raise ValueError('基准价或促销价无效')
            if 'percent_off' in r:
                pct=Decimal(str(r['percent_off']))
                if not pct.is_finite() or not 0<=pct<=100 or msrp*(100-pct)!=price*100:
                    errors[ref].add('折扣与金额不完全相等，需核实舍入或口径')
            scope=(pid,r['channel'],r['audience'])
            for other in scopes[scope]:
                left,right=intervals[other]
                if max(begin,left)<min(end,right) and any(
                  offers[other].get(k)!=r.get(k) for k in ('price','msrp','currency','tax','terms','coupon')):
                    errors[ref].add('同范围时段冲突 '+other)
                    errors['offer/'+other].add('同范围时段冲突 '+oid)
            scopes[scope].append(oid)
        except (ValueError, KeyError, InvalidOperation) as exc: errors[ref].add(str(exc))
    result={}
    for mid,m in modules.items():
        ref='module/'+mid
        pid,oid=m.get('product_id'),m.get('offer_id')
        pr,of=products.get(pid,{}),offers.get(oid,{})
        if not pr or errors.get('product/'+str(pid)):
            errors[ref].add('产品需要确认')
        if any(k in m and m[k]!=v for k,v in identity.items()): errors[ref].add('交付范围不一致')
        try:
            require(m,'medium product_id')
            for k in ('sku','variant','bundle','name'):
                if k in m and m[k]!=pr.get(k): errors[ref].add('与产品不符 '+k)
            claims=m.get('claim_ids',[])
            if not isinstance(claims,list) or (claims and not isinstance(pr.get('approved_claim_ids'),list)) or any(
                 c not in pr.get('approved_claim_ids',[]) for c in claims):
                errors[ref].add('主张未获批准')
            if oid is not None or any(k in m for k in ('price','percent_off','coupon','terms','msrp')):
                require(m,'offer_id channel audience use_at')
                if not of or errors.get('offer/'+oid): errors[ref].add('优惠需要确认')
                else:
                    for k in ('channel','product_id','audience','tax','currency','price','msrp','percent_off','terms','coupon'):
                        if k in m and m[k]!=of.get(k): errors[ref].add('与优惠不符 '+k)
                    start,end=intervals[oid]
                    at=stamp(m['use_at'])
                    if not start<=at<end: errors[ref].add('使用时间不在有效期，预告须单独审核')
                    if 'until' in m and not at<stamp(m['until'])<=end: errors[ref].add('展示时段不匹配')
        except (ValueError,KeyError) as exc: errors[ref].add(str(exc))
        evidence=[sources.get(v.get('source')) for v in (pr,of) if v]
        result[mid]=dict(state='NEED_CONFIRMATION' if errors.get(ref) else 'CONSISTENT',
                        digest=fingerprint([identity,m,pr,of,evidence]))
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

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('current',type=Path)
    ap.add_argument('--previous',type=Path)
    args=ap.parse_args()
    try:
        res=compare(json.loads(args.current.read_text(encoding='utf8')),
                    json.loads(args.previous.read_text(encoding='utf8')) if args.previous else None)
    except (OSError,AttributeError,TypeError,ValueError,KeyError) as exc:
        ap.error(str(exc))
    print(json.dumps(res,ensure_ascii=False,indent=2))
    raise SystemExit(1 if res['issues'] else 0)
