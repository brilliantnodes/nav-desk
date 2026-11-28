#!/usr/bin/env python3
"""Check a NAV Desk Studio live-run record against the chain, after every
transaction has finalized, and write the result next to it as
<record>-check.json (pattern of coupon-cover/tools/verify.py).

    /home/claude/live-venv/bin/python tools/verify.py examples/live-studio-<tag>.json [--code-rev <commit the run deployed>]

For every recorded transaction: re-read it from the chain and compare its
status and execution result with the record; for every reading (strike,
confirm), decode its result from the receipt and compare kind, reason, NAV,
previous NAV and date with the record and with the attempt log the contract
keeps for the day. Then: the deployed code (gen_getContractCode) must be byte
for byte contracts/nav_desk.py (as committed at --code-rev, or the working
tree); every day's status, NAV, marks and settlement must equal the record's
final view; the contract's balance must equal locked subscriptions + pool +
credited; the netting day (day 2) must match model/worked_example.py to the
wei.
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
sys.path.insert(0, str(ROOT / "model"))
import worked_example  # noqa: E402

READ_FIELDS = ("kind", "reason", "nav", "prev", "date")


def decoded(lr):
    res = lr.get("result")
    if isinstance(res, dict):
        res = res.get("payload")
    try:
        raw = base64.b64decode(res)
        return calldata.decode(raw[1:]) if raw[:1] == b"\x00" else raw[1:].decode("utf-8", "replace")
    except Exception:
        return res


def main():
    path = Path(sys.argv[1])
    rec = json.loads(path.read_text())
    c = create_client(chain=studionet, account=create_account())
    rpc = lambda m, p: c.provider.make_request(method=m, params=p)["result"]  # noqa: E731
    view = lambda fn, a: c.read_contract(address=addr, function_name=fn, args=a)  # noqa: E731
    addr = rec["contract"]["address"]
    rows, ok = [], True
    readings = {}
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
        r = s.get("result")
        if s["fn"] in ("strike", "confirm") and isinstance(r, dict) and "kind" in r:
            got = decoded(lr)
            got = got if isinstance(got, dict) else {}
            row["reading"] = {f: got.get(f) for f in READ_FIELDS}
            match &= all(got.get(f) == r.get(f) for f in READ_FIELDS)
            readings.setdefault(str(s["args"][0]), []).append([s["fn"]] + [r.get(f) for f in READ_FIELDS])
        row["match"] = match
        ok &= match
        rows.append(row)
    code = base64.b64decode(rpc("gen_getContractCode", [addr]))
    rev = sys.argv[sys.argv.index("--code-rev") + 1] if "--code-rev" in sys.argv else ""
    local = subprocess.run(["git", "show", f"{rev}:./contracts/nav_desk.py"], cwd=ROOT, capture_output=True, check=True).stdout if rev \
        else (ROOT / "contracts" / "nav_desk.py").read_bytes()
    code_check = {"compared_with": rev or "working tree", "deployed_sha256": hashlib.sha256(code).hexdigest(), "committed_sha256": hashlib.sha256(local).hexdigest(),
                  "recorded_sha256": rec["contract"].get("code_sha256")}
    code_check["match"] = code == local and code_check["recorded_sha256"] in (None, code_check["deployed_sha256"])
    ok &= code_check["match"]
    totals = view("totals", [])
    bal = int(rpc("eth_getBalance", [addr, "latest"]), 16)
    out = {"record": path.name, "transactions": len(rows), "contract": addr, "totals": totals, "balance": str(bal),
           "balance_reconciles": bal == int(totals["locked_subscriptions"]) + int(totals["pool"]) + int(totals["credited"]),
           "counters_add_up": totals["adds_up"] is True and totals["shares_add_up"] is True}
    ok &= out["balance_reconciles"] and out["counters_add_up"]
    days = {}
    for k, want in ((rec.get("final") or {}).get("days") or {}).items():
        g = view("day", [int(k)])
        same = all(g.get(f) == want.get(f) for f in ("status", "decided", "struck", "marks", "settled", "unfunded", "settlement", "seen"))
        logged = [[a["mode"]] + [a.get(f) for f in READ_FIELDS] for a in g.get("attempts", [])]
        days[k] = {"status": g.get("status"), "nav": (g.get("decided") or {}).get("nav"), "settled": g.get("settled"), "marks": g.get("marks"),
                   "matches_record": same, "attempts_match_record": logged == readings.get(k, [])}
        ok &= same and days[k]["attempts_match_record"]
    out["days"] = days
    # the netting day against the model, to the wei
    o2 = view("orders", [2, 0])["orders"] if "2" in days else []
    if o2:
        d2 = view("day", [2])
        subs = [(x["who"], int(x["amount"])) for x in o2 if x["side"] == "S"]
        reds = [(x["who"], int(x["amount"])) for x in o2 if x["side"] == "R"]
        m = worked_example.settle(d2["decided"]["nav"], 4, int(d2["settlement"]["pool_before"]), subs, reds)
        net = {"model_pool_after": m["pool_after"], "chain_pool_after": d2["settlement"]["pool_after"],
               "model_orders": [(x["shares"], x["cost"], x["refund"]) for x in m["subscriptions"]] + [x["payout"] for x in m["redemptions"]],
               "chain_orders": [(x["shares"], x["cost"], x["refund"]) for x in o2 if x["side"] == "S"] + [x["payout"] for x in o2 if x["side"] == "R"]}
        net["match"] = net["model_pool_after"] == net["chain_pool_after"] and [list(x) if isinstance(x, tuple) else x for x in net["model_orders"]] == \
            [list(x) if isinstance(x, tuple) else x for x in net["chain_orders"]]
        out["netting_day_vs_model"] = net
        ok &= net["match"]
    out["code"] = code_check
    out["accounts"] = {r: str(int(rpc("eth_getBalance", [a, "latest"]), 16)) for r, a in rec["accounts"].items()}
    out["all_match"] = ok
    out["rows"] = rows
    check = path.with_name(path.stem + "-check.json")
    check.write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1, default=str))
    bad = [r for r in rows if not r["match"]]
    if bad:
        print("MISMATCH:", json.dumps(bad, indent=1, default=str)[:2000])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
