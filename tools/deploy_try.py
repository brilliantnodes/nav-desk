#!/usr/bin/env python3
"""Deploy the try contract behind the live page (design section 10) on Studio
and write config/try.json with its address.

    LIVE_KEY_DIR=/home/claude/ic-keys-navdesk /home/claude/live-venv/bin/python tools/deploy_try.py <tag> [--t0 <unix>|auto] [--days 5000] [--pool 20]

The notice pages must be the try pages of the same tag (python3
tools/make_pages.py try <tag> --days <K>), served at
  https://nav-desk.brilliantnodes.com/notices/<tag>/<k>-<date>.html
The contract's URL template carries t0 and the period, so the pages switch at
the contract's own times: https://nav-desk.brilliantnodes.com/notices/<tag>/{k}-{date}.html?t0=<t0>&p=20

Terms: Harbourline Global Balanced Fund, Class A Acc (fictional), d = 4,
P = 20 min, offsets publish 2, strike close 8, confirm open 8, confirm close
14 min, K days (default 5,000, about 69 days), minimum subscription 1 GEN,
minimum redemption 100,000 micro-shares (0.1 share), pool floor 0, release
disabled; then the manager posts a standing pool (default 20 GEN). t0 'auto'
is the next whole minute 12 minutes from now.

A new throwaway manager account is made and funded from Studio's faucet; its
key stays in LIVE_KEY_DIR (studio-try-<tag>.json), never printed. Run it again
to redeploy if Studio's state is reset: the page reads the address from
config/try.json.
"""
import hashlib
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_pages  # noqa: E402
import studio as S  # noqa: E402
from studio import G, log, minute  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://nav-desk.brilliantnodes.com/notices"
args = sys.argv[1:]
TAG = args[0]


def opt(name, default=""):
    return args[args.index(name) + 1] if name in args else default


P = 20
OFF = {"publish": 2, "strike_close": 8, "confirm_open": 8, "confirm_close": 14}
DAYS = int(opt("--days", "5000"))
POOL = int(opt("--pool", "20"))
T0 = opt("--t0", "auto")
T0 = (int(time.time()) // 60 + 12 + 1) * 60 if T0 == "auto" else int(T0)


def contract_terms():
    return make_pages.contract_terms(TAG, T0, P, DAYS)


def main():
    stem = f"try-{TAG}"
    log(f"try contract, tag {TAG}, t0 = {minute(T0)} UTC, {DAYS} days of {P} min")
    acc = S.make_accounts(stem, ("manager",), fund=POOL + 20)
    code = (ROOT / "contracts" / "nav_desk.py").read_text()
    tx, addr, r = S.deploy("manager", code, [json.dumps(contract_terms())])
    log(f"deployed at {addr} ({tx}): {r.get('status')}")
    ptx, pr = S.send("manager", addr, "post_reserve", [], value=POOL * G)
    log(f"standing pool {POOL} GEN: {pr.get('status')} {pr.get('result')}")
    cfg = {"network": "studionet", "address": addr, "deploy_tx": tx, "pool_tx": ptx, "manager": acc["manager"], "tag": TAG, "t0": T0, "t0_utc": minute(T0),
           "period_minutes": P, "offsets_minutes": OFF, "days": DAYS, "last_day_closes_utc": minute(T0 + ((DAYS - 1) * P + OFF["confirm_close"]) * 60),
           "url_template": contract_terms()["url_template"], "pages": f"{SITE}/{TAG}/", "special_days": {"3": "estimated then final", "5": "corrected", "7": "suspended", "rule": "k mod 8"},
           "code_sha256": hashlib.sha256(code.encode()).hexdigest(), "deployed_at_utc": S.utc(), "terms": contract_terms(),
           "check": {"terms": S.view(addr, "terms", []), "pool": S.view(addr, "pool", []), "calendar_0": S.view(addr, "calendar", [0])}}
    out = ROOT / "config" / "try.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(cfg, indent=1) + "\n")
    log(f"written {out}")


if __name__ == "__main__":
    main()
