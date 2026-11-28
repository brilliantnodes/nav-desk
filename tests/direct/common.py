"""Shared fixtures and builders for NAV Desk's direct-mode tests.

Everything here is fictional: Harbourline Global Balanced Fund (Class A Acc,
ISIN QZHRBLGB0A10; Class B Acc, QZHRBLGB0B19 - QZ is a user-assigned country
code, so no real ISIN starts with it), its administrator Corvane Fund
Administration Ltd, and the investors. Only test GEN moves.

Every helper that changes state checks both invariants of design section 8
right after its step (balanced()): paid_in - withdrawn = locked subscriptions
+ pool + credited, and holdings + locked redemption shares = total shares.
"""

import json
import os
import re
import sys
from datetime import date as _date, datetime, timedelta, timezone

import pytest

from tests.direct.conftest import to_hex

CONTRACT = os.environ.get("ND_CONTRACT", "contracts/nav_desk.py")  # mutation runs and the v0.6 build point elsewhere
G = 10**18

FUND = "Harbourline Global Balanced Fund"
CLASS = "Class A Acc"
ISIN = "QZHRBLGB0A10"
ISIN_B = "QZHRBLGB0B19"  # Class B Acc of the same fund
ISIN_OTHER = "QZOSTVKA0A19"  # another fund
ADMIN = "Corvane Fund Administration Ltd"
URL_TPL = "https://nav-desk.brilliantnodes.com/notices/test/{k}-{date}.html"
D0 = "2026-12-07"
P = 20  # minutes
OFF = {"publish": 2, "strike_close": 8, "confirm_open": 8, "confirm_close": 14}
K = 50


def ts(s: str) -> int:
    return int(datetime.fromisoformat(s + ":00+00:00").timestamp())


def iso(t: int) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000Z")


def fmt(t: int) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M")


DEPLOY = ts("2026-12-01 09:00")
T0 = ts("2026-12-01 10:00")


def cal(k: int, t0: int = T0, p: int = P, off=None) -> dict:
    off = off or OFF
    s = t0 + k * p * 60
    return {"date": (_date.fromisoformat(D0) + timedelta(days=k)).isoformat(), "cut_off": s, "publish": s + off["publish"] * 60,
            "strike_close": s + off["strike_close"] * 60, "confirm_open": s + off["confirm_open"] * 60, "confirm_close": s + off["confirm_close"] * 60}


def url(k: int) -> str:
    return URL_TPL.replace("{k}", str(k)).replace("{date}", cal(k)["date"])


def terms(**over) -> dict:
    t = {
        "fund_name": FUND, "class_name": CLASS, "isin": ISIN, "administrator": ADMIN, "url_template": URL_TPL,
        "number_format": {"decimal_separator": ".", "thousands_separator": "", "decimals": 4}, "currency_label": "test GEN",
        "dealing_date_0": D0, "t0": fmt(T0), "period_minutes": P, "offsets_minutes": dict(OFF), "days": K,
        "min_subscription_wei": "1", "min_redemption_micro": 100000, "pool_floor_wei": "0", "release_allowed": True,
    }
    t.update(over)
    return t


# ------------------------------------------------------------------ pages

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")


def long_date(k: int) -> str:
    d = _date.fromisoformat(cal(k)["date"])
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


HEADER = [ADMIN, f"Daily NAV notices - {FUND}"]
PREFIX = f"{FUND} {CLASS} (ISIN {ISIN})"
PREFIX_B = f"{FUND} Class B Acc (ISIN {ISIN_B})"


def final_line(nav="1.0234", k=0, word="final", prefix=PREFIX) -> str:
    return f"{prefix}: {word} NAV per share for {long_date(k)}: {nav} test GEN"


def corrected_line(new="1.0241", prev="1.0234", k=0, prefix=PREFIX) -> str:
    return f"{prefix}: corrected NAV per share for {long_date(k)}: {new} test GEN (previously {prev} test GEN)"


def suspended_line(k=0, prefix=PREFIX, ufn=True) -> str:
    return f"{prefix}: dealing in {CLASS} is suspended for {long_date(k)}" + (" until further notice" if ufn else "")


def estimated_line(nav="1.0230", k=0, prefix=PREFIX) -> str:
    return f"{prefix}: estimated NAV per share for {long_date(k)}: {nav} test GEN"


def page(*lines, head=None, extra=()) -> str:
    out = list(HEADER if head is None else head) + list(lines) + list(extra)
    return "\n".join(out) + "\n"


def isin_lines(text: str, isin: str = ISIN) -> list:
    return [ln for ln in text.split("\n") if isin in ln.upper()]


def answer(lines, wrap=True) -> str:
    s = json.dumps({"lines": list(lines)})
    return "```json\n" + s + "\n```" if wrap else s


# ------------------------------------------------------------------ the environment


class Hook:
    """Records what the contract posts: on='finalized' messages to itself and
    transfers to accounts (withdraw)."""

    def __init__(self):
        self.msgs = []
        self.sent = []

    def __call__(self, vm, req):
        if not isinstance(req, dict):
            return None
        for k in ("PostMessage", "EmitInternalMessage"):  # GenVM v0.2, v0.6
            if k in req:
                self.msgs.append(req[k])
                return {"ok": None}
        for k in ("EmitExternalMessage", "EthSend"):
            if k in req:
                d = req[k]
                self.sent.append((d["address"].as_hex.lower(), int(d["value"])))
                return {"ok": None}
        return None


class E:
    pass


def make_env(direct_vm, direct_deploy, accounts, t=None, at=DEPLOY):
    direct_vm.warp(iso(at))
    direct_vm.sender = accounts["manager"]
    direct_vm.value = 0
    c = direct_deploy(CONTRACT, json.dumps(t if t is not None else terms()))
    h = Hook()
    direct_vm._gl_call_hook = h
    e = E()
    e.vm, e.c, e.hook, e.msgs, e.sent = direct_vm, c, h, h.msgs, h.sent
    e.acc = accounts
    e.hex = {n: to_hex(a).lower() for n, a in accounts.items()}
    e.paid_in = 0
    e.now = at
    return e


@pytest.fixture
def accounts(direct_alice, direct_bob, direct_charlie, direct_owner):
    return {"manager": direct_owner, "ann": direct_alice, "bob": direct_bob, "carol": direct_charlie}


@pytest.fixture
def env(direct_vm, direct_deploy, accounts):
    return make_env(direct_vm, direct_deploy, accounts)


@pytest.fixture
def mod(env):
    for m in list(sys.modules.values()):
        if getattr(m, "NavDesk", None) is not None and hasattr(m, "_interpret"):
            return m
    raise RuntimeError("contract module not found")


def balanced(e):
    """Both invariants, after every step."""
    t = e.c.totals()
    out = sum(v for _a, v in e.sent)
    assert int(t["paid_in"]) == e.paid_in, (t, e.paid_in)
    assert int(t["withdrawn"]) == out, (t, out)
    assert int(t["paid_in"]) - int(t["withdrawn"]) == int(t["locked_subscriptions"]) + int(t["pool"]) + int(t["credited"]), t
    assert t["adds_up"] is True and t["shares_add_up"] is True, t
    assert int(t["free_shares"]) + int(t["locked_shares"]) == int(t["total_shares"]), t
    free = locked = claim = 0
    for n in e.acc:
        h = e.c.holdings(e.hex[n])
        free, locked, claim = free + int(h["free"]), locked + int(h["locked"]), claim + int(h["claimable"])
    assert free == int(t["free_shares"]) and locked == int(t["locked_shares"]), (free, locked, t)
    assert claim == int(t["credited"]), (claim, t)
    return t


def _who(e, who):
    return e.acc[who] if isinstance(who, str) else who


def at(e, when):
    if when is not None:
        e.now = when
    e.vm.warp(iso(e.now))


def sub(e, who, value, when=None):
    at(e, when)
    e.vm.sender = _who(e, who)
    e.vm.value = value
    try:
        out = e.c.subscribe()
    finally:
        e.vm.value = 0
    e.paid_in += value
    balanced(e)
    return out


def reserve(e, value, who="manager", when=None):
    at(e, when)
    e.vm.sender = _who(e, who)
    e.vm.value = value
    try:
        out = e.c.post_reserve()
    finally:
        e.vm.value = 0
    e.paid_in += value
    balanced(e)
    return out


def call(e, fn, *args, who="carol", when=None):
    at(e, when)
    e.vm.sender = _who(e, who)
    e.vm.value = 0
    out = getattr(e.c, fn)(*args)
    balanced(e)
    return out


def red(e, who, shares, when=None):
    return call(e, "redeem", shares, who=who, when=when)


def mocks(e, text, ans=None, html=None):
    """One page for the next reading; the model's answer defaults to an honest copy."""
    e.vm.clear_mocks()
    if text is not None:
        e.vm.mock_web(r"^https://nav-desk\.brilliantnodes\.com/notices/test/.*$", {"status": 200, "body": text})
        e.vm.mock_llm(r"(?s).*copy lines from a fund administrator.*", answer(isin_lines(text)) if ans is None else ans)


def strike(e, k=0, text=None, ans=None, when=None, who="carol"):
    mocks(e, page(final_line(k=k)) if text is None else text, ans)
    return call(e, "strike", k, who=who, when=cal(k)["publish"] + 30 if when is None else when)


def confirm(e, k=0, text=None, ans=None, when=None, who="carol"):
    mocks(e, page(final_line(k=k)) if text is None else text, ans)
    return call(e, "confirm", k, who=who, when=cal(k)["confirm_open"] + 30 if when is None else when)


def close(e, k=0, when=None, who="carol"):
    c = cal(k)
    d = e.c.day(k)
    if when is None:
        when = max(e.now, c["confirm_close"] if d["status"] == "STRUCK" else c["strike_close"])
    return call(e, "close", k, who=who, when=when)


def meth(m) -> str:
    cd = m["calldata"]
    return cd["method"] if "method" in cd else cd[""]


def deliver(e):
    """Run the posted on='finalized' messages as the network does once the
    posting transaction is finalized: sent by the contract to itself."""
    msgs = list(e.msgs)
    del e.msgs[:]
    out = []
    for m in msgs:
        assert m["on"] == "finalized" and int(m["value"]) == 0, m
        e.vm.warp(iso(e.now))
        e.vm.sender = e.vm._contract_address
        e.vm.value = 0
        out.append((meth(m), getattr(e.c, meth(m))(*m["calldata"].get("args", []))))
        balanced(e)
    return out


def settle(e, when=None, who="carol"):
    return call(e, "settle_next", who=who, when=when)


def withdraw(e, who, amount=0):
    out = call(e, "withdraw", amount, who=who)
    return out


def claim(e, who) -> int:
    return int(e.c.holdings(e.hex[who])["claimable"])


def free(e, who) -> int:
    return int(e.c.holdings(e.hex[who])["free"])


def final_day(e, k=0, nav="1.0234"):
    """Strike at nav, let the window close, deliver the marks, settle."""
    r = strike(e, k, page(final_line(nav, k=k)))
    assert r["status"] == "STRUCK", r
    close(e, k)
    deliver(e)
    return settle(e)


def seed_shares(e, who, value, k=0, nav="1.0000"):
    """Give `who` shares on day k (a FINAL day at nav)."""
    r = sub(e, who, value, when=cal(k)["cut_off"] - 60 if e.now < cal(k)["cut_off"] - 60 else None)
    assert r["ok"] is True and r["day"] == k, r
    return final_day(e, k, nav)
