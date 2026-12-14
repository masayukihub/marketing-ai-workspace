"""Check JP daily totals supplied in memory or by file. No remote calls or writes."""
import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

KEYS = ("brand", "project", "sku", "variant", "bundle", "channel", "scope")


def day(raw):
    value = date.fromisoformat(raw)
    if raw != value.isoformat():
        raise ValueError("Use YYYY-MM-DD in JST")
    return value


def assess(data):
    through = day(data["expected_through_jst"])
    days = [(through - timedelta(days=n)).isoformat() for n in range(6, -1, -1)]
    seen, reports = set(), []
    if not isinstance(data["series"], list) or not data["series"]:
        raise ValueError("Provide at least one series")
    for group in data["series"]:
        key = tuple(group[k] for k in KEYS)
        if not all(isinstance(k, str) and k == k.strip() and k for k in key) or key in seen:
            raise ValueError("Missing or duplicate scope")
        seen.add(key)
        if not isinstance(group["rows"], list):
            raise ValueError("Require daily rows")
        daily, conflict = {}, set()
        for row in group["rows"]:
            if row["kind"] in ("blank", "formula_zero", "forecast", "unknown"):
                continue
            if row["kind"] != "actual":
                raise ValueError("Unknown reporting status")
            stamp = row["date_jst"]
            if day(stamp) > through:
                continue
            n = row.get("units")
            if type(n) is not int or n < 0:
                raise ValueError("Actual units must be a nonnegative integer")
            if n == 0 and row.get("zero_verified") is not True:
                continue
            if daily.setdefault(stamp, n) != n:
                conflict.add(stamp)
        for stamp in conflict:
            daily.pop(stamp)
        missing = [d for d in days if d not in daily]
        reports.append(dict(zip(KEYS, key), last_actual=max(daily, default=None),
            last_positive=max((d for d, n in daily.items() if n > 0), default=None),
            missing=missing, conflicting=sorted(conflict), complete=not missing,
            units_7d=None if missing else sum(daily[d] for d in days)))
    return dict(window_jst=[days[0], days[-1]], series=reports, publish_authorized=False)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("file", nargs="?", default="-")
    args = ap.parse_args()
    try:
        raw = sys.stdin.buffer.read() if args.file == "-" else Path(args.file).read_bytes()
        report = assess(json.loads(raw.decode("utf-8-sig")))
    except (ValueError, TypeError, KeyError, OSError, AttributeError, OverflowError):
        ap.error("Invalid input. Check coverage scope, statuses, units and dates.")
    print(json.dumps(report, ensure_ascii=False))
    raise SystemExit(int(any(not r["complete"] or r["conflicting"] for r in report["series"])))
