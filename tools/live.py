#!/usr/bin/env python3
"""Run NAV Desk live on GenLayer Studio: the four recorded cases of design
section 11 on one contract, every transaction recorded (pattern of
coupon-cover/tools/live.py).

    LIVE_KEY_DIR=/home/claude/ic-keys-navdesk /home/claude/live-venv/bin/python tools/live.py <tag> [--t0 <unix>|auto] [--lead <minutes>] [--period <minutes>]

The pages must already be live at
  https://nav-desk.brilliantnodes.com/notices/<tag>/<k>-<date>.html
(python3 tools/make_pages.py run <tag>, then published by the main session).

The contract: Harbourline Global Balanced Fund, Class A Acc (fictional),
d = 4, days 0-4, period P = 15 min by default (offsets publish 2, strike
close 8, confirm open 8, confirm close 14 min; the try contract uses
P = 20), minimum subscription 1 GEN, minimum redemption 100,000
micro-shares, release disabled, a 3 GEN pool. t0 'auto' is the next whole
minute 12 minutes from now (t0 must be at least 10 minutes after the
deploy). The whole run takes about 100 minutes, inside a two-hour limit.

Timeline (s_k = t0 + k * P):
  before t0   deploy; post_reserve 3 GEN; a refused post_reserve from carol
              (credited back); day 0 orders: Bob 3 GEN, Carol 2 GEN
  day 0       seed: strike (FINAL 1.0198), confirm (seen), close (FINAL),
              settle once its finality marks arrive (Bob's shares)
  day 1       CORRECTED: Ann 2 GEN; strike (1.0210), confirm before the
              page's correction (seen), confirm from s_1 + 11 min, sent
              again until s_1 + 13.5 min if it has not decided
              (corrected 1.0215, previously 1.0210): FINAL 1.0215, re-priced
  day 2       NETTING: Ann 5 GEN and Bob redeems 2,000,000 micro-shares
              (placed once day 0 is settled and day 2 is open); strike
              (1.0234), confirm (seen), close: the worked example to the wei
  day 3       SUSPENDED: Carol 1 GEN; strike: SUSPENDED, refunded
  day 4       ESTIMATED THEN FINAL: Ann 1 GEN; strike at s_4 + 2.25 min
              (estimate: nothing), strike at s_4 + 6 min (FINAL 1.0241),
              confirm (seen), close
  end         settle every day as its marks arrive; withdraw for every
              account; totals, the contract balance and the code hash recorded

Writes examples/live-studio-<tag>.json. Fictional pages; test GEN only.
"""
import hashlib
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_pages  # noqa: E402
import studio as S  # noqa: E402
from studio import G, log, minute, until, utc  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://nav-desk.brilliantnodes.com/notices"
args = sys.argv[1:]
TAG = args[0]


def opt(name, default=""):
    return args[args.index(name) + 1] if name in args else default


P = int(opt("--period", "15"))
LEAD = int(opt("--lead", "12"))
T0 = opt("--t0", "auto")
T0 = (int(time.time()) // 60 + LEAD + 1) * 60 if T0 == "auto" else int(T0)
OFF = {"publish": 2, "strike_close": 8, "confirm_open": 8, "confirm_close": 14}
REC_PATH = ROOT / "examples" / f"live-studio-{TAG}.json"
CODE = ROOT / "contracts" / "nav_desk.py"
REC = {"net": "studio", "tag": TAG, "t0": T0, "t0_utc": minute(T0), "period_minutes": P, "offsets_minutes": OFF, "contract": {}, "accounts": {},
       "cases": {}, "steps": [], "finality": {}}


def save():
    REC_PATH.parent.mkdir(parents=True, exist_ok=True)
    REC_PATH.write_text(json.dumps(REC, indent=1, default=str))


def s(k):
    return T0 + k * P * 60


def contract_terms():
    return make_pages.contract_terms(TAG, T0, P, len(make_pages.RUN_PLAN))


ADDR = [""]


def step(case, role, fn, fargs, value=0, expect=None):
    log(f"{case}: {fn}{tuple(fargs)} from {role}" + (f" value {value}" if value else ""))
    try:
        tx, r = S.send(role, ADDR[0], fn, fargs, value)
    except Exception as e:
        tx, r = None, {"status": "SEND_FAILED", "error": str(e)[:300]}
    entry = {"case": case, "at": utc(), "from": REC["accounts"][role], "role": role, "fn": fn, "args": fargs, "value": str(value), "tx": tx,
             **{k: v for k, v in r.items() if k != "votes"}}
    if r.get("votes"):
        entry["votes"] = r["votes"]
    if expect is not None:
        entry["expect"] = expect
    REC["steps"].append(entry)
    save()
    log(f"  -> {r.get('status')} / {r.get('execution')} / {json.dumps(r.get('result'), default=str)[:300]}")
    return tx, r


def day(k):
    return S.view(ADDR[0], "day", [k])


def settled(k):
    d = day(k)
    return d.get("settled") is True


def try_settle(k, t_decided):
    """Send settle_next for day k once its marks are in (polls the view first: no transaction is wasted)."""
    d = day(k)
    if d.get("settled") or d.get("status") == "NO_ORDERS":
        return True
    if d.get("status") not in ("FINAL", "SUSPENDED", "CONFLICT", "UNDECIDED"):
        return False
    m = d.get("marks") or {}
    if not m.get("decision") or (d.get("struck") is not None and not m.get("strike")):
        return False
    REC["finality"][f"day{k}_marks_after_s"] = round(time.time() - t_decided)
    step(f"settle day {k}", "carol", "settle_next", [], expect=REC["cases"].get(str(k), {}).get("expect", ""))
    return settled(k)


def main():
    log(f"tag {TAG}, t0 = {minute(T0)} UTC, P = {P} min")
    REC["accounts"] = S.make_accounts(REC_PATH.stem, ("manager", "ann", "bob", "carol"))
    save()
    code = CODE.read_text()
    tx, addr, r = S.deploy("manager", code, [json.dumps(contract_terms())])
    ADDR[0] = addr
    REC["contract"] = {"address": addr, "deploy_tx": tx, "deploy_status": r.get("status"), "code_sha256": hashlib.sha256(code.encode()).hexdigest(),
                       "terms": contract_terms()}
    log(f"contract deployed at {addr} ({tx})")
    for k, (kind, a, a2) in enumerate(make_pages.RUN_PLAN):
        REC["cases"][str(k)] = {"case": make_pages.RUN_CASE[k], "kind": kind, "page": f"{SITE}/{TAG}/{k}-{make_pages.day_date(k)}.html",
                                "expect": make_pages.expect_of(kind, a, a2)}
    save()
    if time.time() > T0 - 120:
        log("WARNING: setup is late for t0; day 0 orders may land on day 1")
    step("pool: post_reserve 3 GEN", "manager", "post_reserve", [], value=3 * G, expect="ok, pool 3 GEN")
    step("pool: post_reserve from a non-manager (credited back)", "carol", "post_reserve", [], value=G, expect="ok false, refunded")
    step("day 0 order: Bob subscribes 3 GEN", "bob", "subscribe", [], value=3 * G, expect="day 0")
    step("day 0 order: Carol subscribes 2 GEN", "carol", "subscribe", [], value=2 * G, expect="day 0")
    step("refused: strike before the publish time", "carol", "strike", [0], expect="error: published from")

    decided = {}
    done = set()

    def poll():
        for k in sorted(decided):
            if k not in done and all(j in done for j in decided if j < k) and try_settle(k, decided[k]):
                done.add(k)
        if 0 in done and "netting" not in done and time.time() >= s(2) - P * 60 + 5 and time.time() < s(2) - 30:
            done.add("netting")
            step("day 2 order (netting): Ann subscribes 5 GEN", "ann", "subscribe", [], value=5 * G, expect="day 2")
            step("day 2 order (netting): Bob redeems 2,000,000 micro-shares", "bob", "redeem", [2_000_000], expect="day 2")

    def at(ts, fn):
        while time.time() < ts:
            poll()
            until(min(ts, time.time() + 15))
        fn()

    def decide(k):
        decided[k] = time.time()

    def confirm_until(k, last, case, expect):
        """Confirm from +11 min; send again (until +13.5 min) while the reading has not yet decided the day."""
        n = 0
        while True:
            n += 1
            _tx, r = step(case + (f" (try {n})" if n > 1 else ""), "bob", "confirm", [k], expect=expect)
            res = r.get("result") if isinstance(r.get("result"), dict) else {}
            if res.get("status") in ("FINAL", "SUSPENDED", "CONFLICT") or time.time() >= last or day(k).get("status") != "STRUCK":
                return
            time.sleep(15)

    events = [
        (s(0) + 140, lambda: step("day 0: strike", "carol", "strike", [0], expect="FINAL 10198: STRUCK")),
        (s(0) + 200, lambda: step("day 1 order: Ann subscribes 2 GEN", "ann", "subscribe", [], value=2 * G, expect="day 1")),
        (s(0) + 500, lambda: step("day 0: confirm", "carol", "confirm", [0], expect="seen")),
        (s(0) + 845, lambda: (step("day 0: close", "carol", "close", [0], expect="FINAL 10198"), decide(0))),
        (s(1) + 140, lambda: step("day 1: strike", "carol", "strike", [1], expect="FINAL 10210: STRUCK")),
        (s(1) + 500, lambda: step("day 1: confirm before the correction", "carol", "confirm", [1], expect="seen")),
        (s(1) + 660, lambda: (confirm_until(1, s(1) + 810, "day 1: confirm after the correction", "CORRECTED 10215 (previously 10210): FINAL 10215"), decide(1))),
        (s(2) + 60, lambda: step("day 3 order: Carol subscribes 1 GEN", "carol", "subscribe", [], value=G, expect="day 3")),
        (s(2) + 140, lambda: step("day 2: strike", "carol", "strike", [2], expect="FINAL 10234: STRUCK")),
        (s(2) + 500, lambda: step("day 2: confirm", "carol", "confirm", [2], expect="seen")),
        (s(2) + 845, lambda: (step("day 2: close", "carol", "close", [2], expect="FINAL 10234"), decide(2))),
        (s(3) + 60, lambda: step("day 4 order: Ann subscribes 1 GEN", "ann", "subscribe", [], value=G, expect="day 4")),
        (s(3) + 140, lambda: (step("day 3: strike", "carol", "strike", [3], expect="SUSPENDED"), decide(3))),
        (s(4) + 135, lambda: step("day 4: strike while the page shows the estimate", "carol", "strike", [4], expect="ESTIMATED: nothing")),
        (s(4) + 360, lambda: step("day 4: strike after the final figure", "carol", "strike", [4], expect="FINAL 10241: STRUCK")),
        (s(4) + 500, lambda: step("day 4: confirm", "carol", "confirm", [4], expect="seen")),
        (s(4) + 845, lambda: (step("day 4: close", "carol", "close", [4], expect="FINAL 10241"), decide(4))),
    ]
    for ts, fn in events:
        if time.time() > ts + 120:
            log(f"WARNING: running {(time.time() - ts):.0f} s late")
        at(ts, fn)
    deadline = time.time() + 2400
    while any(k not in done for k in decided) and time.time() < deadline:
        poll()
        time.sleep(15)
    for role, a in REC["accounts"].items():
        if int(S.view(ADDR[0], "holdings", [a])["claimable"]) > 0:
            step(f"withdraw ({role})", role, "withdraw", [0])
    final = {"days": {str(k): day(k) for k in range(5)}, "orders": {str(k): S.view(ADDR[0], "orders", [k, 0]) for k in range(5)},
             "totals": S.view(ADDR[0], "totals", []), "pool": S.view(ADDR[0], "pool", []), "contract_balance": str(S.balance(ADDR[0])),
             "holdings": {r: S.view(ADDR[0], "holdings", [a]) for r, a in REC["accounts"].items()}}
    REC["final"] = final
    save()
    t = final["totals"]
    log(f"contract balance {final['contract_balance']} vs locked {t['locked_subscriptions']} + pool {t['pool']} + credited {t['credited']}")
    log(f"record written to {REC_PATH}")


if __name__ == "__main__":
    main()
