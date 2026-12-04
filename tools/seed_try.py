#!/usr/bin/env python3
"""Seed the try contract try2 with dealt days that a reviewer can claim (design
note v4, section 11): a batch of 16 consecutive dealing days from the next open
one; on every day whose error notice can be claimed or refused (k mod 8 = 0,
1, 2, 4, 6) two keeper accounts place orders, and a third drives the day to
settlement (strike, confirm, close, settle_next) exactly as a reviewer could.

    LIVE_KEY_DIR=<a folder for this batch's throwaway keys> python tools/seed_try.py [--days 16] [--config config/try2.json]

(The scheduled job .github/workflows/seed-try2.yml runs it daily with --days 12.)

Orders per seeded day: k1 subscribes 1 GEN, k2 subscribes 1 GEN, and once k2
holds settled shares it also redeems 200,000 micro-shares (0.2 share), so the
day carries subscription lines and a redemption (the fund's line). Days with
k mod 8 = 3, 5, 7 (try1's special days) are left without orders.

A batch spans 16 x 20 minutes plus settlement, about 5.6 hours; a seeded day
stays claimable for 10 days (the claim window), so one batch a day keeps
unclaimed days available. The keeper accounts are fresh each batch, funded
from Studio's faucet; no secret is needed. Appends the batch to
examples/seed-try2.json (days seeded, every transaction, settlement results).
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import studio as S  # noqa: E402
from studio import G, log, minute, until, utc  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
args = sys.argv[1:]


def opt(name, default=""):
    return args[args.index(name) + 1] if name in args else default


CFG = json.loads((ROOT / opt("--config", "config/try2.json")).read_text())
ADDR, T0, P, DAYS = CFG["address"], int(CFG["t0"]), int(CFG["period_minutes"]), int(CFG["days"])
N = int(opt("--days", "16"))
SEED = (0, 1, 2, 4, 6)
OUT = ROOT / "examples" / "seed-try2.json"
BATCH = {"started_utc": utc(), "contract": ADDR, "accounts": {}, "days": [], "steps": [], "settled": {}}


def s(k):
    return T0 + k * P * 60


def save():
    hist = json.loads(OUT.read_text()) if OUT.exists() else {"contract": ADDR, "batches": []}
    if hist["batches"] and hist["batches"][-1]["started_utc"] == BATCH["started_utc"]:
        hist["batches"][-1] = BATCH
    else:
        hist["batches"].append(BATCH)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(hist, indent=1, default=str) + "\n")


def step(what, role, fn, fargs, value=0):
    log(f"{what}: {fn}{tuple(fargs)} from {role}")
    try:
        tx, r = S.send(role, ADDR, fn, fargs, value)
    except Exception as e:
        tx, r = None, {"status": "SEND_FAILED", "error": str(e)[:300]}
    BATCH["steps"].append({"what": what, "at": utc(), "role": role, "fn": fn, "args": fargs, "value": str(value), "tx": tx,
                           **{k: v for k, v in r.items() if k != "votes"}})
    save()
    log(f"  -> {r.get('status')} / {r.get('execution')} / {json.dumps(r.get('result'), default=str)[:200]}")
    return r


def main():
    now = time.time()
    first = max(0, int((now - T0) // (P * 60)) + 1)  # the open day (its cut-off s_k is ahead)
    if s(first) - now < 150:
        first += 1  # too close to its cut-off for two orders
    days = [k for k in range(first, min(first + N, DAYS)) if k % 8 in SEED]
    BATCH["days"] = days
    log(f"seeding try2 at {ADDR}: days {days} (t0 {minute(T0)} UTC, P {P} min)")
    BATCH["accounts"] = S.make_accounts("seed-try2", ("keeper", "k1", "k2"), fund=60)
    save()
    decided, done = {}, set()

    def try_settle(k):
        d = S.view(ADDR, "day", [k])
        if d.get("settled"):
            return True
        if d.get("status") not in ("FINAL", "SUSPENDED", "CONFLICT", "UNDECIDED"):
            return False
        m = d.get("marks") or {}
        if not m.get("decision") or (d.get("struck") is not None and not m.get("strike")):
            return False
        step(f"day {k}: settle", "keeper", "settle_next", [])
        d = S.view(ADDR, "day", [k])
        if d.get("settled"):
            BATCH["settled"][str(k)] = {"status": d.get("status"), "decided": d.get("decided"), "filled": d.get("filled"), "settled_at": d.get("settled_at")}
            save()
        return bool(d.get("settled"))

    def poll():
        for k in sorted(decided):
            if k not in done and all(j in done for j in decided if j < k) and try_settle(k):
                done.add(k)

    def at(ts, fn):
        while time.time() < ts:
            poll()
            until(min(ts, time.time() + 10))
        fn()

    def orders(k):
        step(f"day {k} order: k1 subscribes 1 GEN", "k1", "subscribe", [], value=G)
        step(f"day {k} order: k2 subscribes 1 GEN", "k2", "subscribe", [], value=G)
        free = int(S.view(ADDR, "holdings", [BATCH["accounts"]["k2"]]).get("free") or 0)
        if free >= 200_000 and time.time() < s(k) - 20:
            step(f"day {k} order: k2 redeems 200,000 micro-shares", "k2", "redeem", [200_000])

    events = []
    for k in days:
        events.append((max(time.time(), s(k - 1) + 60), lambda k=k: orders(k)))
        events.append((s(k) + 150, lambda k=k: step(f"day {k}: strike", "keeper", "strike", [k])))
        events.append((s(k) + 500, lambda k=k: step(f"day {k}: confirm", "keeper", "confirm", [k])))
        events.append((s(k) + 845, lambda k=k: (step(f"day {k}: close", "keeper", "close", [k]), decided.__setitem__(k, time.time()))))
    events.sort(key=lambda e: e[0])
    for ts, fn in events:
        at(ts, fn)
    deadline = time.time() + 1800
    while any(k not in done for k in decided) and time.time() < deadline:
        poll()
        time.sleep(10)
    BATCH["finished_utc"] = utc()
    BATCH["claimable"] = S.view(ADDR, "claimable", [])
    save()
    log(f"batch done: settled {sorted(done)}; claimable now {json.dumps(BATCH['claimable'])[:300]}")


if __name__ == "__main__":
    main()
