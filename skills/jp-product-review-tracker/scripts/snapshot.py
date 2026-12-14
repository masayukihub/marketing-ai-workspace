"""Compare ordered public review snapshots offline. No network, writes or implicit merges."""
import argparse
from datetime import datetime
import hashlib
import json
import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit


SCOPE = ("market", "product", "channel", "shop", "source_url", "scope")
KINDS = {"buyer", "waiting", "question", "creator", "background"}
LINK_KEYS = {"key", "prev_access_key", "secret", "token", "api_key", "access_token",
             "auth", "password", "email", "signature", "sig", "x-amz-signature"}


def required(row, key):
    if not isinstance(row, dict) or not isinstance(row.get(key), str) or not row[key].strip():
        raise ValueError(f"missing or invalid {key}")
    return row[key].strip()


def stable_id(parts):
    data = json.dumps(parts, ensure_ascii=False, separators=(",", ":")).encode("utf8")
    return hashlib.sha256(data).hexdigest()[:24]


def public_url(data):
    raw = required(data, "source_url")
    url = urlsplit(raw)
    if (url.scheme not in ("http", "https") or not url.hostname or url.username is not None
            or any(k.lower() in LINK_KEYS for k, _ in parse_qsl(url.query + "&" + url.fragment, keep_blank_values=True))
            or "/preview/" in url.path or any(c.isspace() for c in raw)):
        raise ValueError("public source URL required; remove private preview links and tokens")
    return raw


def as_time(s):
    stamp = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("timezone required")
    return stamp


def parse_record(row, scope, batch_id, as_of):
    market, product, channel, shop = scope[:4]
    if any(row.get(key, value) != value for key, value in (
            ("batch_id", batch_id), ("market", market), ("channel", channel), ("shop", shop))):
        raise ValueError("record belongs to another batch or source")
    if required(row, "product") != product:
        raise ValueError("SKU mismatch, split products first")
    review_id = required(row, "review_id")
    eid = stable_id([market, product, channel, shop, review_id])
    kind = required(row, "kind")
    relation = row.get("relation", "original")
    state = row.get("state", "unknown")
    if not all(isinstance(v, str) for v in (kind, relation, state)):
        raise ValueError("invalid kind, relation or state")
    if kind not in KINDS or relation not in {"original", "followup", "repost"}:
        raise ValueError("invalid kind or relation")
    if state not in {"open", "resolved", "unknown"} or (state != "unknown" and kind not in {"buyer", "creator"}):
        raise ValueError("only direct experiences can carry issue status")
    if relation == "repost" and state != "unknown":
        raise ValueError("a repost cannot change an issue's state")
    if "case_id" in row or relation != "original":
        case = stable_id([market, product, "linked", required(row, "case_id")])
        basis = required(row, "case_basis")
    else:
        case = stable_id([market, product, "standalone", eid])
        basis = None
    stars = row.get("stars")
    if stars is not None and (type(stars) not in (float, int) or not 1 <= stars <= 5
                              or row.get("rating_scope") != "review" or kind not in {"buyer", "waiting"}):
        raise ValueError("only verified, per-review stars are accepted")
    published = row.get("published_at")
    if published is not None and as_time(required(row, "published_at")) > as_time(as_of):
        raise ValueError("published after snapshot")
    return dict(market=market, product=product, channel=channel, shop=shop,
                evidence_id=eid, review_id=review_id, case_id=case, case_basis=basis,
                kind=kind, relation=relation, state=state, stars=stars,
                published_at=published, source_url=public_url(row), excerpt=required(row, "excerpt"))


def parse_source(src, batch_id, as_of):
    scope = tuple(required(src, key) for key in SCOPE)
    public_url(src)
    if src.get("batch_id", batch_id) != batch_id:
        raise ValueError("source batch mismatch")
    status = required(src, "status")
    if status not in {"complete", "partial", "blocked", "unverified"}:
        raise ValueError("unknown source coverage")
    rows = src.get("records")
    if not isinstance(rows, list) or (status in {"blocked", "unverified"} and rows):
        raise ValueError("records must be a list, empty for inaccessible sources")
    if not rows and status == "complete" and src.get("zero_confirmed") is not True:
        raise ValueError("zero requires explicit evidence; use unverified if unknown")
    if rows and src.get("zero_confirmed"):
        raise ValueError("non-empty page cannot be confirmed zero")
    note = required(src, "limitation") if status != "complete" else None
    records = {}
    for row in rows:
        item = parse_record(row, scope, batch_id, as_of)
        if records.setdefault(item["evidence_id"], item) != item:
            raise ValueError("conflicting versions of a review within a batch")
    return scope, status, note, records


def delta(before, now, prior_open):
    added = sorted(now.keys() - before.keys())
    edited = sorted(k for k in now.keys() & before.keys() if now[k] != before[k])
    resolved = [k for k in added + edited if now[k]["state"] == "resolved"
                and now[k]["case_id"] in prior_open]
    return dict(
        added=added, edited=edited,
        followups=[k for k in added + edited if now[k]["relation"] == "followup"],
        reposts=[k for k in added if now[k]["relation"] == "repost"],
        resolved=resolved, not_seen=sorted(before.keys() - now.keys())
    )


def summarize_cases(evidence):
    groups = {}
    for item in evidence:
        if item["kind"] == "background":
            continue
        key = (item["market"], item["product"])
        cases = groups.setdefault(key, {})
        case = cases.setdefault(item["case_id"], {"evidence_ids": [], "direct_kinds": set()})
        case["evidence_ids"].append(item["evidence_id"])
        if item["relation"] != "repost":
            case["direct_kinds"].add(item["kind"])
    out = []
    for (market, product), cases in sorted(groups.items()):
        for group in cases.values():
            group["direct_kinds"] = sorted(group["direct_kinds"])
        out.append(dict(market=market, product=product, cases=cases,
                        observed_cases=sum(bool(x["direct_kinds"]) for x in cases.values())))
    return out


def compare(batches):
    history = {}
    seen_ids = {}
    previous_time = None
    result = None
    for batch in batches:
        batch_id, as_of = required(batch, "batch_id"), required(batch, "as_of")
        timestamp = as_time(as_of)
        data = hashlib.sha256(json.dumps(batch, sort_keys=True, allow_nan=False).encode()).hexdigest()
        replay = batch_id in seen_ids
        if replay and seen_ids[batch_id] != data:
            raise ValueError("batch id reused with different content")
        if previous_time is not None and (timestamp < previous_time or (timestamp == previous_time and not replay)):
            raise ValueError("provide snapshots in chronological order")
        previous_time = timestamp
        seen_ids[batch_id] = data
        sources = batch.get("sources")
        if not isinstance(sources, list) or not sources:
            raise ValueError("nonempty source list required")
        coverage, evidence, pending = [], {}, {}
        seen = set()
        for src in sources:
            scope, status, note, records = parse_source(src, batch_id, as_of)
            if scope in seen:
                raise ValueError("duplicate source scope in one batch")
            seen.add(scope)
            for eid, item in records.items():
                if evidence.setdefault(eid, item) != item:
                    raise ValueError("conflicting evidence across scopes")
            base = history.get(scope)
            diff = None
            if status != "complete":
                comparison = "unverified"
            elif base is None:
                comparison = "not_comparable" if history else "baseline"
            else:
                comparison = "compared"
                before = base["records"]
                open_cases = {r["case_id"] for r in before.values() if r["state"] == "open"}
                open_cases -= {r["case_id"] for r in before.values() if r["state"] == "resolved"}
                diff = delta(before, records, open_cases)
            if status == "complete":
                pending[scope] = dict(as_of=as_of, batch_id=batch_id, records=records)
            coverage.append({
                **dict(zip(SCOPE, scope)), "status": status, "limitation": note,
                "observed_count": len(records) if status == "complete" or records else None,
                "previous_complete_at": base["as_of"] if base else None,
                "previous_batch_id": base["batch_id"] if base else None,
                "previous_count": len(base["records"]) if base else None,
                "comparison": comparison, "changes": diff,
                "evidence_ids": sorted(records),
            })
        missing = [{**dict(zip(SCOPE, key)), "previous_complete_at": row["as_of"],
                    "previous_batch_id": row["batch_id"]}
                   for key, row in history.items() if key not in seen]
        history.update(pending)
        result = dict(schema="jp-voc/1", batch_id=batch_id, as_of=as_of,
                      source_coverage=coverage, not_rechecked=missing, evidence=list(evidence.values()),
                      product_cases=summarize_cases(evidence.values()))
    if result is None:
        raise ValueError("no batch supplied")
    return result


def load_batch(path):
    raw = sys.stdin.buffer.read() if str(path) == "-" else path.read_bytes()
    return json.loads(raw.decode("utf-8-sig"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+", help="JSON files oldest to newest, - for one stdin batch")
    args = parser.parse_args()
    try:
        if args.files.count(Path("-")) > 1:
            parser.error("only one stream input is allowed")
        result = compare(load_batch(path) for path in args.files)
    except (OSError, ValueError, TypeError, OverflowError) as exc:
        parser.error(str(exc))
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode("utf8"))


if __name__ == "__main__":
    main()
