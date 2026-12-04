#!/usr/bin/env python3
"""Top up try2's error reserve (or its pool) from the manager account that
deployed it, and pay owed claims if any.

    LIVE_KEY_DIR=/home/claude/ic-keys-navdesk /home/claude/live-venv/bin/python tools/topup_try.py [--reserve <GEN>] [--pool <GEN>] [--config config/try2.json]

The manager's key is the one tools/deploy_try_v2.py kept (studio-try-try2.json
in LIVE_KEY_DIR). With no amount it only reports the reserve, the pool, the
owed queue and the claimable days. Test GEN only.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import studio as S  # noqa: E402
from studio import G, log  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
args = sys.argv[1:]


def opt(name, default=""):
    return args[args.index(name) + 1] if name in args else default


def main():
    cfg = json.loads((ROOT / opt("--config", "config/try2.json")).read_text())
    addr = cfg["address"]
    S.load_account(f"try-{cfg['tag']}", "manager")
    reserve, pool = float(opt("--reserve", "0")), float(opt("--pool", "0"))
    if reserve > 0:
        _tx, r = S.send("manager", addr, "post_error_reserve", [], value=int(reserve * G))
        log(f"error reserve +{reserve:g} GEN: {r.get('status')} {r.get('result')}")
    if pool > 0:
        _tx, r = S.send("manager", addr, "post_reserve", [], value=int(pool * G))
        log(f"pool +{pool:g} GEN: {r.get('status')} {r.get('result')}")
    pol = S.view(addr, "error_policy", [])
    if int(pol.get("owed_claims") or 0) > 0 or int(pol.get("pool_due") or 0) > 0:
        _tx, r = S.send("manager", addr, "pay_owed", [])
        log(f"pay_owed: {r.get('status')} {r.get('result')}")
        pol = S.view(addr, "error_policy", [])
    log(f"reserve {int(pol['error_reserve']) / G:g} GEN (floor {int(pol['min_error_reserve_wei']) / G:g}), owed claims {pol['owed_claims']}, "
        f"live claims {pol['live_claims']}, pool {int(S.view(addr, 'pool', [])['pool']) / G:g} GEN")
    log(f"claimable: {json.dumps(S.view(addr, 'claimable', []))[:400]}")


if __name__ == "__main__":
    main()
