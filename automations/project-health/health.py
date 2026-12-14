"""Report project freshness and weekly collection evidence. No web, writes or approvals."""
import argparse
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re

CN = timezone(timedelta(hours=8))
RUNS = Path('automations/gtm-sync/runs')
REQUIRED = {'s30-mini', 'lock-ultra-max', 'homerunpet', 'daily-station'}


def field(path, key):
    """Read the repository's specific flat scalars. Ambiguous YAML fails closed."""
    matches = re.findall(r'(?m)^' + re.escape(key) + r':[ \t]*([^#\n]*)', path.read_text(encoding='utf-8'))
    return matches[0].strip().strip('"\'') if len(matches) == 1 else ''


def instant(value):
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return dt.astimezone(CN) if dt.tzinfo else None
    except (ValueError, OverflowError):
        return None


def day(value):
    dt = instant(value)
    if dt:
        return dt.date()
    try:
        return date.fromisoformat(value)
    except (ValueError, TypeError):
        return None


def age_class(value, at, limit):
    d = day(value)
    if not d:
        return 'unknown'
    return 'future' if d > at else 'old' if (at - d).days > limit else 'recent'


def project(path, at, limit):
    ident = path.parent.name
    if not re.fullmatch(r'[a-z0-9_-]{1,96}', ident) or field(path, 'project_id') != ident:
        raise ValueError('项目目录与身份不匹配')
    status = field(path, 'status')
    declared = field(path, 'freshness_status_at_manifest_update') or field(path, 'freshness_status')
    state = day(field(path, 'state_as_of'))
    age = (at - state).days if state else None
    if age is None or age < 0 or not status:
        freshness = 'unknown'
    elif (status == 'active' and age > limit) or declared == 'stale':
        freshness = 'stale'
    else:
        freshness = 'current' if declared == 'current' else 'unknown'
    return dict(id=ident, state_date=state.isoformat() if state else None, age=age,
                active=status == 'active', freshness=freshness)


def inspect_run(obj, at, limit):
    sources = obj['sources']
    when = instant(obj['generated_at'])
    scope = obj.get('project_id')
    if not (obj.get('schema_version') == 1 and when and when.date() <= at and
            isinstance(sources, list) and sources and
            ((scope is None and obj.get('scope_type') == 'CANDIDATE_NOT_BOOTSTRAPPED') or
             (isinstance(scope, str) and re.fullmatch('[a-z0-9_-]{1,96}', scope)
              and obj.get('scope_type') == 'FORMAL_PROJECT'))):
        raise ValueError('批次缺失、时间无效或项目类型不匹配')
    refs = [s.get('evidence_ref') for s in sources]
    if not all(isinstance(x, str) and x for x in refs) or len(set(refs)) != len(refs):
        raise ValueError('来源重复或无标识')
    checks = Counter()
    attempts, good, gaps = [], [], Counter()
    for src in sources:
        last, attempt = instant(src.get('last_successful_sync')), instant(src.get('last_attempt_at'))
        if attempt and attempt.date() <= at:
            attempts.append(attempt)
        if last and last.date() <= at:
            good.append(last)
        cls = age_class(src.get('source_as_of'), at, limit)
        src_date = day(src.get('source_as_of'))
        if src_date and attempt and src_date > attempt.date():
            cls = 'future'
        checks[cls] += 1
        ok = (src.get('status') == 'success' and src.get('coverage_complete') is True
              and src.get('truncated') is False and not src.get('error_code')
              and attempt and last == attempt and attempt.date() <= at)
        if not ok:
            category = src.get('status')
            gaps[category if category in ('partial', 'not_configured', 'failed') else 'other'] += 1
    complete = (not gaps and obj.get('collection_status') == 'COMPLETE'
                and obj.get('formal_state_updated') is False and obj.get('approval_status') == 'NOT_EVALUATED')
    return dict(scope=scope or '候选', latest=when.isoformat(), age=(at - when.date()).days,
                latest_attempt=max(attempts).date().isoformat() if attempts else None,
                last_source_success=max(good).date().isoformat() if good else None,
                total=len(refs), covered=len(refs)-sum(gaps.values()), gaps=dict(gaps),
                unknown=checks['unknown'], old=checks['old'], recent=checks['recent'],
                abnormal=checks['future'],
                complete=complete, business_review='需单独核实')


def verified_pair(prev, curr, receipts, at, limit):
    """Require two distinct adjacent live run attestations and scope-matched manifests."""
    if not isinstance(receipts, list) or len(receipts) < 2:
        return False
    first, last = receipts[-2:]
    if not all(isinstance(r, dict) for r in (first, last)):
        return False
    if not all(isinstance(r.get('run'), str) and r['run'].isdigit() and
               all(r.get(flag) is True for flag in
                   ('default_branch', 'live_feishu', 'checkpoint_uploaded', 'draft_verified', 'coverage_checked'))
               for r in (first, last)):
        return False
    if (int(first['run']) >= int(last['run']) or last.get('previous_run') != first['run']
            or last.get('checkpoint_restored') is not True or not curr or prev.keys() != curr.keys()):
        return False
    for group, receipt in ((prev, first), (curr, last)):
        if not isinstance(receipt.get('run_refs'), list) or sorted(obj.get('run_ref', '') for obj in group.values()) != sorted(receipt['run_refs']):
            return False
        if len(set(receipt['run_refs'])) != len(group) or not all(receipt['run_refs']):
            return False
        for obj in group.values():
            stats = inspect_run(obj, at, limit)
            if not stats['complete'] or stats['abnormal'] or not all(
                    str(s.get('kind', '')).startswith('feishu_') for s in obj['sources']):
                return False
    for key, obj in curr.items():
        old = prev[key]
        if (obj['project_id'] != old['project_id'] or obj['run_ref'] == old['run_ref']
                or obj['run_type'] != 'INCREMENTAL' or old['run_type'] not in ('BASELINE','INCREMENTAL')
                or instant(obj['generated_at']) <= instant(old['generated_at'])
                or age_class(obj['generated_at'], at, limit) != 'recent'):
            return False
        before = {(s['kind'], s['evidence_ref']): instant(s['last_attempt_at']) for s in old['sources']}
        after = {(s['kind'], s['evidence_ref']): instant(s['last_attempt_at']) for s in obj['sources']}
        if before.keys() != after.keys() or any(after[k] <= before[k] or
                (at-after[k].date()).days > limit for k in after):
            return False
    return True


def load_runs(folder, pattern):
    return {f.name: json.loads(f.read_text(encoding='utf-8')) for f in sorted(folder.glob(pattern))}


def health(root, at, previous=None, receipts=None):
    limit = int(field(root/'skills/project-context-resolver/config/freshness.yaml', 'active_project_max_age_days'))
    if limit < 0:
        raise ValueError('无效时限')
    projects = [project(p, at, limit) for p in sorted((root/'projects').glob('*/project.yaml'))]
    missing = sorted(REQUIRED - {p['id'] for p in projects})
    docs = root/'chatgpt/gtm-sync-status.md'
    pending = docs.exists() and 'CLOUD_DEPLOYED_AUTH_PENDING' in docs.read_text(encoding='utf-8')
    runs = load_runs(root/RUNS, '*.json')
    cloud = {name: v for name,v in runs.items() if name.startswith('cloud-')}
    ok = bool(previous and receipts and verified_pair(load_runs(previous, 'cloud-*.json'), cloud,
              json.loads(receipts.read_text(encoding='utf-8')), at, limit))
    latest = {}
    for name, obj in runs.items():
        info = inspect_run(obj, at, limit)
        info['kind'] = '云端' if name in cloud else '历史'
        key = (info['kind'], info['scope'] if obj.get('project_id') else name)
        if key not in latest or info['latest'] > latest[key]['latest']:
            latest[key] = info
    reports = sorted(latest.values(), key=lambda r:(r['kind'],r['scope']))
    stale = [p['id'] for p in projects if p['active'] and p['freshness']!='current']
    todos = []
    if missing:
        todos.append('P0 · 缺少项目登记，核对 '+ '、'.join(missing))
    if stale:
        todos.append('P0 · 按范围刷新正式资料并集中复核 '+ '、'.join(stale)+'。确认前只做只读审计和审核准备。')
    if not ok:
        todos.append('P0 · 云端连续两轮验收证据不足。核实云端读取权限、真实覆盖、加密状态恢复和脱敏审核提案。')
    if pending:
        todos.append('P1 · 仓库记录仍为云端授权待确认。核对最新运行回执，避免重复初始化。')
    absent = [p['id'] for p in projects if p['active'] and not any(r['scope']==p['id'] for r in reports)]
    if absent:
        todos.append('P1 · 未见登记采集记录，核实是否应纳入周更范围 '+ '、'.join(absent)+'。')
    if any(not r['complete'] for r in reports):
        todos.append('P1 · 逐项复核覆盖缺口。历史设计稿单列，飞书周更继续按已登记的范围验收。')
    if any(r['age']>limit or r['old'] or r['unknown'] or r['abnormal'] for r in reports):
        todos.append('P1 · 对将引用的事实核对原始来源日期和范围，无法确认时保留未知。')
    if any(r['scope']=='候选' for r in reports):
        todos.append('P2 · 将候选项目单独送审，未建档前不并入正式项目。')
    return dict(as_of=at.isoformat(), days=limit, projects=projects, runs=reports, cloud_pair=ok,
                authorization_note='待核对' if pending else '未直接验证', todos=todos)


def markdown(report):
    lines = ['# 项目状态与周更简报', '', f"截至 {report['as_of']}，活跃项目时限 {report['days']} 天，按北京时间计算。",
             '', '## 优先处理', '']
    lines.extend('- '+item for item in report['todos'][:3])
    lines.extend(['','## 正式项目','','| 项目 | 状态依据日期 | 距今天数 | 新鲜度 |',
                  '|---|---|---:|---|'])
    labels = {'stale':'过期','current':'时限内','unknown':'未知'}
    for p in report['projects']:
        lines.append(f"| {p['id']} | {p['state_date'] or '未知'} | {p['age'] if p['age'] is not None else '未知'} | {labels[p['freshness']]} |")
    proof = '两轮回执及清单符合检查条件' if report['cloud_pair'] else '证据不足'
    lines.extend(['','## 各范围最近登记批次','',f'云端周更验收为{proof}。当前授权状态{report["authorization_note"]}。','',
            '| 范围 | 批次 | 最近尝试 | 最近单源成功 | 完整来源 | 来源日期较早 / 未知 / 异常 | 覆盖 |',
            '|---|---|---|---|---:|---:|---|'])
    for r in report['runs']:
        lines.append(f"| {r['scope']} | {r['kind']} {r['latest'][:10]} | {r['latest_attempt'] or '未知'} | "
                     f"{r['last_source_success'] or '未知'} | {r['covered']}/{r['total']} | {r['old']} / {r['unknown']} / {r['abnormal']} | "
                     f"{'完整' if r['complete'] else '不完整'} |")
    lines.extend(['','来源日期超过项目时限仅提示复核。最近单源成功只说明一个来源读取成功。采集与审批分开，正式项目日期、卖点及价格均未由本检查更新。'])
    if len(report['todos'])>3:
        lines.extend(['','## 其余待办','']+['- '+s for s in report['todos'][3:]])
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[2])
    ap.add_argument('--as-of', type=date.fromisoformat, default=datetime.now(CN).date())
    ap.add_argument('--previous-runs', type=Path)
    ap.add_argument('--receipts', type=Path)
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--check', action='store_true')
    args = ap.parse_args()
    try:
        result = health(args.root, args.as_of, args.previous_runs, args.receipts)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, OSError):
        ap.exit(2, '状态输入无效或不完整。请检查正式项目、配置、脱敏清单和回执。\n')
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else markdown(result))
    return int(args.check and any(x.startswith('P0') for x in result['todos']))


if __name__ == '__main__':
    raise SystemExit(main())
