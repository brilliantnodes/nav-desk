#!/usr/bin/env python3
"""Markdown tables for the README from a live-run record and its check
(design section 11: README tables are generated from the JSON records).

    python3 tools/tables.py examples/live-studio-<tag>.json
"""
import json
import sys
from pathlib import Path


def short(r) -> str:
    if not isinstance(r, dict):
        return str(r)[:90]
    keys = ("status", "kind", "reason", "nav", "prev", "n1", "day", "unfunded", "pool_after", "error", "refunded", "amount", "shares")
    return ", ".join(f"{k} {r[k]}" for k in keys if k in r and r[k] not in ("", None))[:160]


def main():
    path = Path(sys.argv[1])
    rec = json.loads(path.read_text())
    check = path.with_name(path.stem + "-check.json")
    chk = json.loads(check.read_text()) if check.exists() else {}
    out = [f"Contract `{rec['contract'].get('address')}` on Studio, code sha256 `{rec['contract'].get('code_sha256', '')[:16]}...`, "
           f"t0 {rec['t0_utc']} UTC, P = {rec['period_minutes']} min." + (f" Verified: all_match = {chk.get('all_match')}." if chk else ""), "",
           "| # | Step | Call | Result | Expected |", "|---|---|---|---|---|"]
    for i, s in enumerate(rec["steps"], 1):
        out.append(f"| {i} | {s['case']} | `{s['fn']}` | {s.get('execution')}: {short(s.get('result'))} | {s.get('expect', '')} |")
    fin = rec.get("final") or {}
    out += ["", "| Day | Case | Status | NAV | Seen | Settled | Pool before | Pool after |", "|---|---|---|---|---|---|---|---|"]
    for k, d in sorted((fin.get("days") or {}).items(), key=lambda x: int(x[0])):
        st = d.get("settlement") or {}
        out.append(f"| {k} | {rec['cases'].get(k, {}).get('case', '')} | {d.get('status')} | {(d.get('decided') or {}).get('nav', '')} | {d.get('seen', '')} | "
                   f"{d.get('settled')} | {st.get('pool_before', '')} | {st.get('pool_after', '')} |")
    t = fin.get("totals") or {}
    if t:
        out += ["", f"Totals: paid in {t['paid_in']}, withdrawn {t['withdrawn']}, locked {t['locked_subscriptions']}, pool {t['pool']}, credited {t['credited']}; "
                f"contract balance {fin.get('contract_balance')}; adds up: {t['adds_up']}; shares add up: {t['shares_add_up']}."]
    if rec.get("finality"):
        out += ["", "Finality marks arrived after (seconds): " + ", ".join(f"{k} {v}" for k, v in rec["finality"].items()) + "."]
    print("\n".join(out))


if __name__ == "__main__":
    main()
