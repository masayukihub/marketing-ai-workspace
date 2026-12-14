"""Compare ordered public review snapshots offline. No network, writes or implicit merges."""
import argparse
from datetime import datetime
import hashlib
import json
import re
import unicodedata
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


def usage_changes(before, now, cutoff, seen_rows, seen_cases):
    added = now.keys() - before.keys()
    first = sorted(added - seen_rows)
    older, undated, originals = [], [], {}
    for eid in first:
        row = now[eid]
        if not row["published_at"]:
            undated.append(eid)
        elif as_time(row["published_at"]) <= cutoff:
            older.append(eid)
        if row["relation"] == "original" and row["kind"] in {"buyer", "creator"}:
            originals.setdefault(row["case_id"], []).append(eid)
    # An older linked post or an edited identity cannot establish a fresh case.
    uncertain = {now[eid]["case_id"] for eid in older}
    uncertain.update(now[eid]["case_id"] for eid in undated
                     if now[eid]["relation"] == "original")
    known = {now[eid]["case_id"] for eid in now.keys() & seen_rows}
    new = {case: ids for case, ids in originals.items()
           if case not in seen_cases and case not in known and case not in uncertain}
    return dict(
        new_usage_case_count=len(new), new_usage_cases=new,
        first_seen=first, first_seen_older=older, undated=undated,
        reappeared=sorted(added & seen_rows),
        known_case_originals=sorted(eid for case, ids in originals.items()
                                    if case in seen_cases or case in known for eid in ids),
        followups=[k for k in first if now[k]["relation"] == "followup"],
        reposts=[k for k in first if now[k]["relation"] == "repost"],
        questions=[k for k in first if now[k]["kind"] == "question" and now[k]["relation"] == "original"],
        waiting=[k for k in first if now[k]["kind"] == "waiting" and now[k]["relation"] == "original"],
        edited=sorted(k for k in now.keys() & before.keys() if now[k] != before[k]),
        not_seen=sorted(before.keys() - now.keys()))


def product_deltas(previous, current, cutoff, seen_rows, seen_cases, replay):
    out = []
    for key in sorted(previous.keys() | current.keys()):
        old_scopes, before = previous.get(key, ({}, {}))
        scopes, now = current.get(key, ({}, {}))
        changes = None
        if not scopes:
            comparison = "not_rechecked"
        elif replay:
            comparison = "replay"
        elif any(s != "complete" for s in (*scopes.values(), *old_scopes.values())):
            comparison = "unverified"
        elif not old_scopes:
            comparison = "baseline" if cutoff is None else "not_comparable"
        elif scopes.keys() != old_scopes.keys():
            comparison = "not_comparable"
        else:
            comparison = "compared"
            changes = usage_changes(before, now, cutoff, seen_rows, seen_cases)
        out.append(dict(market=key[0], product=key[1], comparison=comparison,
                        previous_as_of=cutoff.isoformat() if old_scopes else None, changes=changes))
    return out


def compare(batches):
    history = {}
    seen_ids = {}
    seen_rows, seen_cases, previous = set(), set(), {}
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
        seen_ids[batch_id] = data
        sources = batch.get("sources")
        if not isinstance(sources, list) or not sources:
            raise ValueError("nonempty source list required")
        coverage, evidence, pending, current = [], {}, {}, {}
        seen = set()
        for src in sources:
            scope, status, note, records = parse_source(src, batch_id, as_of)
            if scope in seen:
                raise ValueError("duplicate source scope in one batch")
            seen.add(scope)
            scopes, items = current.setdefault(scope[:2], ({}, {}))
            scopes[scope] = status
            items.update(records)
            for eid, item in records.items():
                if evidence.setdefault(eid, item) != item:
                    raise ValueError("conflicting evidence across scopes")
            base = history.get(scope)
            diff = None
            if replay:
                comparison = "replay"
            elif status != "complete":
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
                      product_cases=summarize_cases(evidence.values()),
                      product_deltas=product_deltas(previous, current, previous_time,
                                                     seen_rows, seen_cases, replay))
        seen_rows.update(evidence)
        seen_cases.update(row["case_id"] for row in evidence.values())
        previous, previous_time = current, timestamp
    if result is None:
        raise ValueError("no batch supplied")
    return result



def check_label(value):
    """Reject malformed labels before passing them to another task."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Invalid handoff label")
    label = unicodedata.normalize("NFKC", value)
    if (not re.fullmatch(r"[\w .+&!()/・,\-]{1,160}", label)
            or re.search(r"//|\.[a-zA-Z]{2,}(?:\b|$)|\b(?:bearer|token|password|secret)\s", label, re.I)):
        raise ValueError("Use a short internal label without links or contact details")


def handoff(report):
    """Select internal references only. No quotes, URLs, notes or permission grants."""
    check_label(report["batch_id"])
    def select(rows, *keys):
        for row in rows:
            for key in ("market", "product", "channel"):
                if key in keys:
                    check_label(row[key])
        return [{key: row[key] for key in keys} for row in rows]

    return dict(
        schema="jp-voc-handoff/1", batch_id=report["batch_id"], as_of=report["as_of"],
        reuse_limit="internal_only", publish_authorized=False,
        source_coverage=select(report["source_coverage"], "market", "product", "channel",
                               "status", "comparison", "evidence_ids"),
        not_rechecked=select(report["not_rechecked"], "market", "product", "channel",
                             "previous_complete_at"),
        product_deltas=select(report["product_deltas"], "market", "product",
                              "comparison", "previous_as_of"),
        evidence=select(report["evidence"], "evidence_id", "kind", "relation", "state"))


def load_batch(path):
    raw = sys.stdin.buffer.read() if str(path) == "-" else path.read_bytes()
    return json.loads(raw.decode("utf-8-sig"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--handoff", action="store_true",
                        help="Only internal references and coverage, without excerpts or source URLs")
    parser.add_argument("files", type=Path, nargs="+", help="JSON files oldest to newest, - for one stdin batch")
    args = parser.parse_args()
    try:
        if args.files.count(Path("-")) > 1:
            parser.error("only one stream input is allowed")
        result = compare(load_batch(path) for path in args.files)
        if args.handoff:
            result = handoff(result)
    except (OSError, ValueError, TypeError, OverflowError) as exc:
        parser.error(str(exc))
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode("utf8"))


if __name__ == "__main__":
    main()
