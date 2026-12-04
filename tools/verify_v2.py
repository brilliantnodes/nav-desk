#!/usr/bin/env python3
"""Check a NAV Desk v2 recorded run (tools/live_v2.py) against the chain after
every transaction has finalized; write <record>-check.json next to it.

    /home/claude/live-venv/bin/python tools/verify_v2.py examples/live-studio-r2a.json [--code-rev <commit>]

For every recorded transaction: re-read it from the chain; status and execution
result must equal the record; for rulings (rule, rule_appeal) and filings the
decoded result must equal the record, and every validator's vote is listed.
Then: the deployed code must be byte for byte contracts/nav_desk_v2.py (at
--code-rev, or the working tree); every claim's state on chain must equal the
record's final view; every paid claim's compensation lines must equal an
independent computation from the day's filled orders (plain integers, as in
model/worked_example_v2.py) to the wei; the contract's balance must equal
locked subscriptions + pool + credited + error reserve + bonds held, and the
counters must add up.
"""
import base64
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from genlayer_py import create_account, create_client
from genlayer_py.abi import calldata
from genlayer_py.chains import studionet

ROOT = Path(__file__).resolve().parents[1]
JUDGED = ("rule", "rule_appeal", "file_claim", "close_claim", "pay_owed", "appeal", "lapse")


def decoded(lr):
    res = lr.get("result")
    if isinstance(res, dict):
        res = res.get("payload")
    try:
        raw = base64.b64decode(res)
        return calldata.decode(raw[1:]) if raw[:1] == b"\x00" else raw[1:].decode("utf-8", "replace")
    except Exception:
        return res


def plain(v):
    if isinstance(v, dict):
        return {k: plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [plain(x) for x in v]
    return v


def lines_of(orders, prev, new, d, de_minimis):
    """Independent of the contract: q = nav * 10^(12-d); FILLED orders only."""
    qw, qc = prev * 10 ** (12 - d), new * 10 ** (12 - d)
    lines, pool = [], 0
    for o in orders:
        if o.get("result") != "FILLED":
            continue
        n = int(o["shares"]) if o["side"] == "S" else int(o["amount"])
        if o["side"] == "S":
            owed, to_pool = (n * (qw - qc), 0) if qw > qc else (0, n * (qc - qw))
        else:
            owed, to_pool = (n * (qc - qw), 0) if qc > qw else (0, n * (qw - qc))
        pool += to_pool
        if owed:
            lines.append({"who": o["who"], "side": o["side"], "owed": str(owed), "payable": owed > de_minimis})
    return lines, pool


def main():
    path = Path(sys.argv[1])
    rec = json.loads(path.read_text())
    c = create_client(chain=studionet, account=create_account())
    rpc = lambda m, p: c.provider.make_request(method=m, params=p)["result"]  # noqa: E731
    addr = rec["contract"]["address"]
    view = lambda fn, a: plain(c.read_contract(address=addr, function_name=fn, args=a))  # noqa: E731
    rows, ok = [], True
    for s in rec["steps"]:
        if not s.get("tx"):
            continue
        t = rpc("eth_getTransactionByHash", [s["tx"]])
        lr = ((t.get("consensus_data") or {}).get("leader_receipt") or [{}])
        lr = lr[0] if isinstance(lr, list) and lr else (lr or {})
        chain_exec = lr.get("execution_result")
        match = chain_exec == s.get("execution") and t.get("status") in ("ACCEPTED", "FINALIZED")
        row = {"case": s["case"], "fn": s["fn"], "tx": s["tx"], "status": t.get("status"), "execution": chain_exec, "recorded_execution": s.get("execution"),
               "votes": (t.get("consensus_data") or {}).get("votes") or {}}
        if s["fn"] in JUDGED and isinstance(s.get("result"), dict):
            got = plain(decoded(lr))
            row["result_matches"] = got == s["result"]
            match &= row["result_matches"]
        row["match"] = match
        ok &= match
        rows.append(row)
    code = base64.b64decode(rpc("gen_getContractCode", [addr]))
    rev = sys.argv[sys.argv.index("--code-rev") + 1] if "--code-rev" in sys.argv else ""
    local = subprocess.run(["git", "show", f"{rev}:./contracts/nav_desk_v2.py"], cwd=ROOT, capture_output=True, check=True).stdout if rev \
        else (ROOT / "contracts" / "nav_desk_v2.py").read_bytes()
    code_check = {"compared_with": rev or "working tree", "deployed_sha256": hashlib.sha256(code).hexdigest(), "committed_sha256": hashlib.sha256(local).hexdigest(),
                  "recorded_sha256": rec["contract"].get("code_sha256")}
    code_check["match"] = code == local and code_check["recorded_sha256"] in (None, code_check["deployed_sha256"])
    ok &= code_check["match"]
    totals = view("totals", [])
    bal = int(rpc("eth_getBalance", [addr, "latest"]), 16)
    held = sum(int(totals[f]) for f in ("locked_subscriptions", "pool", "credited", "error_reserve", "bonds_held"))
    out = {"record": path.name, "transactions": len(rows), "contract": addr, "totals": totals, "balance": str(bal), "balance_reconciles": bal == held,
           "counters_add_up": totals["adds_up"] is True and totals["shares_add_up"] is True}
    ok &= out["balance_reconciles"] and out["counters_add_up"]
    t = view("terms", [])
    pol, d = t["error_policy"], t["number_format"]["decimals"]
    claims = {}
    for k, want in ((rec.get("final") or {}).get("claims") or {}).items():
        g = view("error_claim", [int(k)])
        same = {f: g.get(f) == want.get(f) for f in ("status", "first", "outcome", "remediation", "new", "prev", "bonds", "tier", "pool_line", "reward_to")}
        entry = {"status": g.get("status"), "first": g.get("first"), "appeal": (g.get("appeal") or {}).get("verdict"), "outcome": g.get("outcome"),
                 "remediation": g.get("remediation"), "matches_record": all(same.values())}
        if g.get("outcome") == "REMEDIATE":
            orders = view("orders", [int(k), 0])["orders"]
            mine, pool = lines_of(orders, g["prev"], g["new"], d, int(pol["de_minimis_wei"]))
            chain = view("remediation", [int(k), 0])
            chain_lines = [{f: ln[f] for f in ("who", "side", "owed", "payable")} for ln in chain["lines"]]
            entry["compensation"] = {"lines": chain_lines, "independent": mine, "pool_line": chain["pool_line"], "independent_pool_line": str(pool),
                                     "investor_tier": chain["investor_tier"], "reward": chain["reward"]}
            tier = sum(int(x["owed"]) for x in mine if x["payable"]) + int(chain["reward"])
            entry["compensation"]["match"] = chain_lines == mine and chain["pool_line"] == str(pool) and chain["investor_tier"] == str(tier)
            entry["matches_record"] &= entry["compensation"]["match"]
        claims[k] = entry
        ok &= entry["matches_record"]
    out["claims"] = claims
    out["code"] = code_check
    out["all_match"] = ok
    out["rows"] = rows
    check = path.with_name(path.stem + "-check.json")
    check.write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1, default=str)[:6000])
    bad = [r for r in rows if not r["match"]]
    if bad:
        print("MISMATCH:", json.dumps(bad, indent=1, default=str)[:2000])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
