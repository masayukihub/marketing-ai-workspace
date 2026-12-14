"""Measure paired internal task samples. No collection or personal telemetry."""
import argparse
import csv
import json
from decimal import Decimal as D, InvalidOperation
from pathlib import Path

MINIMUM_PAIRS = 20

def amount(x):
    try:
        n=D(str(x))
    except (InvalidOperation,ValueError):
        raise ValueError('缺少有效的非负数字') from None
    if not n.is_finite() or n<0 or n>D('1e12'):
        raise ValueError('超出有效范围')
    return n

def summarize(rows,maintenance,rate=None,cost=None,*,require_report=False):
    """Keep the original sample calculation unless reporting was requested."""
    seen=set()
    old=new=D(0)
    missing=[]
    pairs=0
    quality=0
    totals={'tokens': [D(0),D(0)],'revisions':[D(0),D(0)]}
    for i,r in enumerate(rows,2):
        case=(r.get('case') or '').strip()
        if not case or case in seen:
            raise ValueError('缺失或重复的样本编号，行 '+str(i))
        seen.add(case)
        if r.get('same_scope')!='yes' or any(not str(r.get(k) or '').strip() for k in ('old_minutes','new_minutes','qa_ok')):
            missing.append(i)
            continue
        old+=amount(r['old_minutes'])
        new+=amount(r['new_minutes'])
        pairs+=1
        quality+=int(r.get('qa_ok')!='yes')
        for key in list(totals):
            if not r.get('old_'+key) or not r.get('new_'+key):
                del totals[key]
            else:
                for j,ver in enumerate(('old','new')):
                    n=amount(r[ver+'_'+key])
                    if n!=int(n): raise ValueError('计数必须是非负整数')
                    totals[key][j]+=n
    if not seen: raise ValueError('需要同一观察期的配对样本')
    eligible=pairs-quality
    ready=not (quality or missing) and eligible>=MINIMUM_PAIRS
    ok=ready if require_report else not (quality or missing)
    net=old-new-amount(maintenance)
    out=dict(mode='report' if require_report else 'sample',ready_for_report=ready,
             minimum_pairs=MINIMUM_PAIRS,eligible_pairs=eligible,
             remaining_pairs=max(0,MINIMUM_PAIRS-eligible),
             pairs=pairs,excluded_rows=missing,qa_failures=quality,review_required=not ok,
             sample_old_minutes=float(old),sample_new_minutes=float(new),
             net_minutes=float(net) if ok else None,
             change_counts={k:int(v[1]-v[0]) for k,v in totals.items()} if pairs else {},
             net_capacity_value=None)
    if ok and rate is not None and cost is not None:
        out['net_capacity_value']=float(round(net*amount(rate)/60-amount(cost),2))
    return out

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('csv_path',type=Path)
    ap.add_argument('--maintenance-minutes',required=True)
    ap.add_argument('--hourly-value')
    ap.add_argument('--added-cost')
    ap.add_argument('--require-report',action='store_true',
                    help='正式复测需至少 20 对合格样本，缺数据或质量不通过时不输出净节省')
    args=ap.parse_args()
    try:
        with args.csv_path.open(encoding='utf-8-sig',newline='') as f:
            reader=csv.DictReader(f)
            if len(set(reader.fieldnames or []))!=len(reader.fieldnames or []):
                raise ValueError('列名重复')
            result=summarize(reader,args.maintenance_minutes,args.hourly_value,args.added_cost,
                             require_report=args.require_report)
    except (ValueError,csv.Error,OSError) as e:
        ap.error(str(e))
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(int(result['review_required']))
