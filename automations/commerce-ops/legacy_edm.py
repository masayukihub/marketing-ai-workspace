"""Diagnose aggregate rate definitions in archived EDM JSON without exporting values."""
import argparse
from collections import Counter
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import sys


def metric(raw, count):
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None, "missing"
    try:
        # A bare number denotes a fraction. Never infer the scale from its size.
        s = str(raw).strip()
        percent = not count and s.endswith("%")
        n = Decimal(s[:-1] if percent else s)
        if not n.is_finite() or n < 0 or n > 10**18 or (count and n != n.to_integral_value()):
            return None, "invalid"
        return n / 100 if percent else n, None
    except (ValueError, InvalidOperation):
        return None, "invalid"


def diagnose(data, tolerance="0.0001"):
    if not isinstance(data, dict) or not isinstance(data.get("records"), list):
        raise ValueError("需提供带 records 数组的归档对象")
    tol, error = metric(tolerance, False)
    if error or tol > Decimal("0.01"):
        raise ValueError("允许的比率绝对误差为 0 到 0.01")
    labels = ["clicks_per_open", "clicks_per_delivered", "undetermined", "ambiguous"]
    counts = dict.fromkeys(labels, 0)
    findings, issues = [], Counter()
    for i, row in enumerate(data["records"], 1):
        faults, values, matches = [], {}, []
        if not isinstance(row, dict):
            faults.append("invalid_record")
            row = {}
        for field in ("opens", "delivered", "clicks", "reported_click_rate"):
            values[field], error = metric(row.get(field), field != "reported_click_rate")
            if error:
                faults.append(error + "_" + field)
        for denom, label in zip(("opens", "delivered"), labels[:2]):
            if values[denom] == 0:
                faults.append("zero_" + denom)
            if values[denom] and values["clicks"] is not None and values["reported_click_rate"] is not None:
                if abs(values["clicks"] / values[denom] - values["reported_click_rate"]) <= tol:
                    matches.append(label)
        if not matches and not faults:
            faults.append("rate_mismatch")
        # A single calculable denominator cannot exclude the other formula.
        label = "undetermined" if faults else ("ambiguous" if len(matches) == 2 else matches[0])
        issues.update(faults)
        counts[label] += 1
        findings.append(dict(index=i, result=label, compatible=matches, issues=faults))
    if not findings:
        issues["empty_records"] += 1
    return dict(rows=len(findings), tolerance=str(tol), counts=counts, issues=dict(issues),
                diagnostics=findings, unique_rate_verified=False,
                scope="仅检测总次数公式的一致性，不支持去重率、分组排名或效果归因。")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("--tolerance", default="0.0001")
    args = cli.parse_args()
    try:
        data = json.loads(args.archive.read_text(encoding="utf-8-sig"), parse_float=Decimal)
        out = diagnose(data, args.tolerance)
    except (ValueError, OSError):
        cli.error("检查文件、records 数组及容差参数")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    counts = out["counts"]
    return int(bool(out["issues"] or counts["ambiguous"] or
                    (counts["clicks_per_open"] and counts["clicks_per_delivered"])))


if __name__ == "__main__":
    sys.exit(main())
