"""Offline, manifest-only asset fingerprints and review impact. Never writes assets."""
import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import stat



def guarded_file(root, name, metadata=False):
    """Open every component relative to its parent, avoiding symlink checks by pathname."""
    if not hasattr(os, 'O_NOFOLLOW') or os.open not in os.supports_dir_fd:
        raise ValueError('平台不支持安全路径检查')
    if not isinstance(name, str) or '\\' in name or ':' in name or any(
            part in ('', '.', '..') or part.startswith('.') for part in name.split('/')):
        raise ValueError('禁止越界路径、隐藏文件和空文件名')
    root = Path(root).absolute()
    flags = os.O_RDONLY | os.O_NOFOLLOW
    fd = os.open(root.anchor, flags | os.O_DIRECTORY)
    try:
        for part in (*root.parts[1:], *name.split('/')[:-1]):
            if part == '..':
                raise ValueError('根目录需为规范路径')
            child = os.open(part, flags | os.O_DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        data = os.open(name.split('/')[-1], flags | os.O_NONBLOCK, dir_fd=fd)
        with os.fdopen(data,'rb') as f:
            before = os.fstat(data)
            if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
                raise ValueError('仅允许普通非链接文件')
            if metadata:
                return json.load(f)
            digest = hashlib.sha256()
            for block in iter(lambda: f.read(1024 * 512), b''):
                digest.update(block)
            after = os.fstat(data)
            if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                raise ValueError('文件检查期间发生变化')
            return digest.hexdigest()
    finally:
        os.close(fd)


def key(s):
    if not isinstance(s,str) or not re.fullmatch(r'[\w.-]{1,100}', s) or s in ('.','..'):
        raise ValueError('标识格式无效')
    return s


def ids(lst):
    if not isinstance(lst,list) or len(set(lst)) != len(lst):
        raise ValueError('重复或无效的引用')
    return sorted(key(v) for v in lst)


def scan(root, manifest, previous=None, only=None, parallel=None):
    scope = {k:key(manifest[k]) for k in ('brand','project')}
    if previous is not None and (previous['scope'] != scope or previous['schema'] != 1):
        raise ValueError('基线品牌或项目不匹配')
    old = previous['assets'] if previous is not None else {}
    rows, proofs, hashes = {}, {}, defaultdict(list)
    issues = []
    if not manifest['assets']:
        raise ValueError('禁止空清单')
    for row in manifest['assets']:
        ident = key(row['id'])
        if ident in rows:
            raise ValueError('存在并行版本冲突，请单独提交一个候选版本')
        if any(row.get(k,v) != v for k,v in scope.items()):
            raise ValueError('品牌或项目不匹配')
        if row.get('status','draft') not in ('draft','review','accepted'):
            raise ValueError('无效状态')
        name = row['path']
        try:
            sha = guarded_file(root, name)
        except FileNotFoundError:
            issues.append('missing:'+ident)
            sha = None
        if sha:
            hashes[sha].append(ident)
        rows[ident] = dict(path=name, version=key(row['version']), channel=key(row['channel']),
                           dependencies=ids(row.get('dependencies', [])),
                           share_with=ids(row.get('share_with', [])), sha256=sha)
        proofs[ident] = (row.get('status','draft'),row.get('review_digest'))
    active = set()

    def bind(ident):
        if ident in active:
            raise ValueError('依赖环')
        row = rows[ident]
        if 'digest' in row:
            return row['digest']
        active.add(ident)
        refs = {}
        for dep in row['dependencies']:
            if dep not in rows:
                issues.append('missing_dependency:'+ident+'/'+dep)
                refs[dep] = None
                continue
            if row['channel'] not in [rows[dep]['channel'], *rows[dep]['share_with']]:
                raise ValueError('跨渠道引用缺少显式授权范围')
            refs[dep] = bind(dep)
        raw = json.dumps([scope,ident,row,refs],sort_keys=True, separators=(',',':')).encode()
        digest = hashlib.sha256(raw).hexdigest() if row['sha256'] and all(refs.values()) else None
        status, proof = proofs[ident]
        if status=='accepted' and (not digest or proof != digest):
            status = 'review'
            issues.append('stale_review:'+ident)
        row.update(digest=digest,status=status)
        active.remove(ident)
        return digest

    for ident in rows:
        bind(ident)
    changed, impacted = [], []
    for ident in sorted(set(old)|set(rows)):
        before, after = old.get(ident,{}), rows.get(ident,{})
        fields = set(before)|set(after)
        if any(before.get(k)!=after.get(k) for k in fields-{'digest','status'}):
            changed.append(ident)
            if before and after and before['version']==after['version']:
                issues.append('same_version_changed:'+ident)
        elif before.get('digest')!=after.get('digest'):
            impacted.append(ident)
    if only is not None:
        if previous is None or not set(only)<=set(rows)|set(old):
            raise ValueError('局部检查需要同项目基线与有效编号')
        issues.extend('out_of_scope:'+k for k in changed if k not in only)
    if parallel is not None:
        if previous is None or parallel['schema'] != 1 or parallel['scope'] != scope:
            raise ValueError('并行候选必须提供同范围基线')
        for k in sorted(set(changed)|set(impacted)):
            base, other, current = (asset_set.get(k,{}).get('digest') for asset_set in
                                    (old, parallel['assets'], rows))
            if other != base and other != current:
                issues.append('parallel_conflict:'+k)
    return dict(schema=1,scope=scope,assets=rows,changed=changed,impacted=impacted,
                removed=sorted(set(old)-set(rows)),issues=sorted(issues),
                duplicates=sorted(sorted(v) for v in hashes.values() if len(v)>1),
                review_changes=sorted(k for k in set(rows)&set(old) if rows[k]['status']!=old[k]['status']),
                content_matches_baseline=(previous is not None and not changed and not impacted and not issues),
                publish_authorized=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    p.add_argument('manifest',type=Path)
    p.add_argument('--previous',type=Path)
    p.add_argument('--only',nargs='+')
    p.add_argument('--parallel',type=Path)
    args=p.parse_args()
    try:
        def load(path):
            return guarded_file(path.parent, path.name, True)
        result=scan(args.root, load(args.manifest), load(args.previous) if args.previous else None, args.only,
                    load(args.parallel) if args.parallel else None)
    except (OSError, TypeError, AttributeError, ValueError, KeyError, RecursionError):
        p.exit(2,'请核对授权路径、唯一版本、依赖、品牌、渠道和基线范围。\n')
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return int(bool(result['issues']))


if __name__=='__main__':
    raise SystemExit(main())
