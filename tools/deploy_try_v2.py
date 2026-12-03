#!/usr/bin/env python3
"""Deploy NAV Desk v2's try contract (try2, design note v4, section 11) on Studio
and write config/try2.json with its address.

    LIVE_KEY_DIR=/home/claude/ic-keys-navdesk /home/claude/live-venv/bin/python tools/deploy_try_v2.py [--t0 <unix>|auto] [--days 5000] [--pool 20] [--reserve 20]

Pages (published from docs/ on main):
  https://nav-desk.brilliantnodes.com/notices/try2/<k>-<date>.html   NAV notices (try1's plan: k mod 8 = 3, 5, 7 special days)
  https://nav-desk.brilliantnodes.com/errors/try2/<k>-<date>.html    NAV error notices (k mod 8: 0 and 4 errors, 1 and 6 not errors, 2 immaterial)

Terms: as try1 (P = 20 min, d = 4, minimum subscription 1 GEN, release
disabled) plus the error policy: tolerance 50 bps, de minimis 0.001 GEN,
claim bond 0.2, appeal bond 0.3, finder reward 0.05 GEN, floor 1 GEN; claim,
response, ruling, appeal and appeal-ruling windows of 14,400 (10 days), 3, 20,
16 and 20 minutes. Then the manager posts a standing pool (20 GEN) and an
error reserve (20 GEN). A new throwaway manager account is made from Studio's
faucet; its key stays in LIVE_KEY_DIR (studio-try-try2.json), never printed.
"""
import hashlib
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_error_pages as me  # noqa: E402
import studio as S  # noqa: E402
from studio import G, log, minute  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TAG = "try2"
args = sys.argv[1:]


def opt(name, default=""):
    return args[args.index(name) + 1] if name in args else default


P = 20
OFF = {"publish": 2, "strike_close": 8, "confirm_open": 8, "confirm_close": 14}
WINDOWS = {"claim_window": 14400, "response_window": 3, "ruling_window": 20, "appeal_window": 16, "appeal_ruling_window": 20}
FLOOR = G
DAYS = int(opt("--days", "5000"))
POOL = int(opt("--pool", "20"))
RESERVE = int(opt("--reserve", "20"))
T0 = opt("--t0", "auto")
T0 = (int(time.time()) // 60 + 13 + 1) * 60 if T0 == "auto" else int(T0)


def terms():
    return me.contract_terms_v2(TAG, T0, P, DAYS, WINDOWS, FLOOR)


def main():
    stem = f"try-{TAG}"
    log(f"try contract {TAG}, t0 = {minute(T0)} UTC, {DAYS} days of {P} min")
    acc = S.make_accounts(stem, ("manager",), fund=POOL + RESERVE + 20)
    code = (ROOT / "contracts" / "nav_desk_v2.py").read_text()
    tx, addr, r = S.deploy("manager", code, [json.dumps(terms())])
    log(f"deployed at {addr} ({tx}): {r.get('status')} {r.get('execution')}")
    if r.get("execution") != "SUCCESS":
        raise SystemExit(f"the deploy failed: {str(r.get('result'))[:200]}")
    ptx, pr = S.send("manager", addr, "post_reserve", [], value=POOL * G)
    log(f"standing pool {POOL} GEN: {pr.get('status')} {pr.get('result')}")
    etx, er = S.send("manager", addr, "post_error_reserve", [], value=RESERVE * G)
    log(f"error reserve {RESERVE} GEN: {er.get('status')} {er.get('result')}")
    cfg = {"network": "studionet", "address": addr, "deploy_tx": tx, "pool_tx": ptx, "error_reserve_tx": etx, "manager": acc["manager"], "tag": TAG,
           "t0": T0, "t0_utc": minute(T0), "period_minutes": P, "offsets_minutes": OFF, "days": DAYS,
           "last_day_closes_utc": minute(T0 + ((DAYS - 1) * P + OFF["confirm_close"]) * 60),
           "url_template": terms()["url_template"], "error_url_template": terms()["error_policy"]["error_url_template"],
           "pages": f"{me.SITE.replace('/errors', '/notices')}/{TAG}/", "error_pages": f"{me.SITE}/{TAG}/",
           "special_days": {"3": "estimated then final", "5": "corrected", "7": "suspended", "rule": "k mod 8"},
           "error_cases": {str(m): {"case": c, "correction_units": u, "expect": me.TRY_EXPECT[m]} for m, (c, u) in me.TRY_CASES.items()},
           "code_sha256": hashlib.sha256(code.encode()).hexdigest(), "deployed_at_utc": S.utc(), "terms": terms(),
           "check": {"terms": S.view(addr, "terms", []), "pool": S.view(addr, "pool", []), "error_policy": S.view(addr, "error_policy", []),
                     "calendar_0": S.view(addr, "calendar", [0])}}
    out = ROOT / "config" / "try2.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(cfg, indent=1) + "\n")
    log(f"written {out}")


if __name__ == "__main__":
    main()
