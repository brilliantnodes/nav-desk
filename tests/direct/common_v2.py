"""Shared fixtures and builders for NAV Desk v2's error-claim tests.

Fictional throughout (the fund, its administrator Corvane Fund Administration
Ltd, the investors). Only test GEN moves. Every helper that changes state
checks the extended invariant right after its step (balanced2): paid_in -
withdrawn = locked subscriptions + pool + credited + error reserve + bonds
held, and the shares invariant of v1.
"""

import json
import os
import sys

import pytest

from tests.direct import common
from tests.direct.common import (  # noqa: F401
    accounts, page, corrected_line, final_line, estimated_line, isin_lines, answer, long_date, cal, terms, iso, G, ISIN, CLASS, FUND, ADMIN,
    PREFIX, DEPLOY, T0, P, OFF, Hook, E, to_hex, at, _who, strike, close, deliver, meth,
)

CONTRACT_V2 = os.environ.get("ND_CONTRACT_V2", "contracts/nav_desk_v2.py")
ERR_TPL = "https://nav-desk.brilliantnodes.com/errors/test/{k}-{date}.html"
POLICY_TEXT = (
    "A NAV calculation error is a mistake made when the NAV per share was computed, using information that was available at the "
    "valuation point: a price, FX rate, position, accrual, fee or number of shares in issue that was already wrong or stale at the "
    "valuation point. Not an error: a figure that was correct as published by its source at the valuation point and revised by that "
    "source later; a corporate action announced after the valuation point; a change of valuation method applied going forward. Where "
    "the administrator's notice does not state what caused the correction, or whether the wrong input was already wrong at the valuation "
    "point, no compensation is due under this policy."
)
MILLI = G // 1000
POLICY = {
    "error_url_template": ERR_TPL, "policy_text": POLICY_TEXT, "tolerance_bps": 50, "de_minimis_wei": str(MILLI),
    "min_error_reserve_wei": str(G), "claim_window": 600, "response_window": 3, "ruling_window": 20, "appeal_window": 16,
    "appeal_ruling_window": 20, "claim_bond_wei": str(G // 5), "appeal_bond_wei": str(3 * G // 10), "finder_reward_wei": str(G // 20),
}
CLAIM_BOND, APPEAL_BOND, REWARD = G // 5, 3 * G // 10, G // 20
COPY_RE = r"(?s).*copy lines from a fund administrator.*"
JUDGE_RE = r"(?s).*You decide one question.*"
ERR_RE = r"^https://nav-desk\.brilliantnodes\.com/errors/test/.*$"
NOTICE_RE = r"^https://nav-desk\.brilliantnodes\.com/notices/test/.*$"

ERR_HEAD = [ADMIN, f"NAV error notices - {FUND}"]
CAUSE_STALE = ("Cause: the price used for one corporate bond held by the fund was stale at the valuation point. "
               "The pricing vendor had published an updated price before the valuation point; the administrator's feed did not take it.")
CAUSE_LATE = ("Cause: the exchange revised the official closing price of one listed holding the next morning. "
              "The price used was the official closing price as published at the valuation point.")


def policy(**over) -> dict:
    p = dict(POLICY)
    p.update(over)
    return p


def terms2(pol=None, **over) -> dict:
    t = terms(**over)
    t["error_policy"] = policy() if pol is None else pol
    return t


def err_page(new="1.0180", prev="1.0234", k=1, cause=CAUSE_STALE, extra=()) -> str:
    return page(corrected_line(new, prev, k=k), head=ERR_HEAD, extra=([cause] if cause else []) + list(extra))


def verdict_json(v: str) -> str:
    return "```json\n" + json.dumps({"verdict": v}) + "\n```"


def balanced2(e):
    """The extended invariant, after every step (also correct for v1, where the
    reserve and the bonds are zero)."""
    t = e.c.totals()
    out = sum(v for _a, v in e.sent)
    assert int(t["paid_in"]) == e.paid_in, (t, e.paid_in)
    assert int(t["withdrawn"]) == out, (t, out)
    er, bh = int(t.get("error_reserve", "0")), int(t.get("bonds_held", "0"))
    assert int(t["paid_in"]) - int(t["withdrawn"]) == int(t["locked_subscriptions"]) + int(t["pool"]) + int(t["credited"]) + er + bh, t
    assert t["adds_up"] is True and t["shares_add_up"] is True, t
    assert int(t["free_shares"]) + int(t["locked_shares"]) == int(t["total_shares"]), t
    free = locked = claim = 0
    for n in e.acc:
        h = e.c.holdings(e.hex[n])
        free, locked, claim = free + int(h["free"]), locked + int(h["locked"]), claim + int(h["claimable"])
    assert free == int(t["free_shares"]) and locked == int(t["locked_shares"]), (free, locked, t)
    assert claim == int(t["credited"]), (claim, t)
    return t


common.balanced = balanced2  # every v1 helper (sub, call, deliver, settle ...) now checks the extended invariant


def make_env2(direct_vm, direct_deploy, accounts, t=None, at_=DEPLOY, reserve_wei=20 * G):
    direct_vm.warp(iso(at_))
    direct_vm.sender = accounts["manager"]
    direct_vm.value = 0
    c = direct_deploy(CONTRACT_V2, json.dumps(t if t is not None else terms2()))
    h = Hook()
    direct_vm._gl_call_hook = h
    e = E()
    e.vm, e.c, e.hook, e.msgs, e.sent = direct_vm, c, h, h.msgs, h.sent
    e.acc = accounts
    e.hex = {n: to_hex(a).lower() for n, a in accounts.items()}
    e.paid_in = 0
    e.now = at_
    if reserve_wei:
        assert ereserve(e, reserve_wei)["ok"] is True
    return e


@pytest.fixture
def env2(direct_vm, direct_deploy, accounts):
    return make_env2(direct_vm, direct_deploy, accounts)


@pytest.fixture
def mod2(env2):
    for m in list(sys.modules.values()):
        if getattr(m, "NavDesk", None) is not None and hasattr(m, "_compensation"):
            return m
    raise RuntimeError("v2 contract module not found")


def pay(e, fn, who, value, *args, when=None):
    at(e, when)
    e.vm.sender = _who(e, who)
    e.vm.value = value
    try:
        out = getattr(e.c, fn)(*args)
    finally:
        e.vm.value = 0
    e.paid_in += value
    balanced2(e)
    return out


def ereserve(e, value, who="manager", when=None):
    return pay(e, "post_error_reserve", who, value, when=when)


def deposit(e, who, value, when=None):
    return pay(e, "deposit", who, value, when=when)


def sub(e, who, value, when=None):
    return pay(e, "subscribe", who, value, when=when)


def call(e, fn, *args, who="carol", when=None):
    at(e, when)
    e.vm.sender = _who(e, who)
    e.vm.value = 0
    out = getattr(e.c, fn)(*args)
    balanced2(e)
    return out


def emocks(e, text, verdict="ERROR", ans=None, judge_raw=None, judge_re=JUDGE_RE):
    """One error notice for the next reading; the copy defaults to an honest copy
    and the judgment to the given verdict."""
    e.vm.clear_mocks()
    if text is not None:
        e.vm.mock_web(ERR_RE, {"status": 200, "body": text})
        e.vm.mock_llm(COPY_RE, answer(isin_lines(text)) if ans is None else ans)
    if verdict is not None or judge_raw is not None:
        e.vm.mock_llm(judge_re, judge_raw if judge_raw is not None else verdict_json(verdict))


def claim_amt(e, who) -> int:
    return int(e.c.holdings(e.hex[who])["claimable"])


def file(e, k=1, who="carol", text=None, statement="", when=None, ans=None, deposit_first=True):
    if deposit_first and claim_amt(e, who) < CLAIM_BOND:
        deposit(e, who, CLAIM_BOND - claim_amt(e, who), when=when)
    emocks(e, err_page(k=k) if text is None else text, verdict=None, ans=ans)
    return call(e, "file_claim", k, statement, who=who, when=when)


def respond(e, k=1, ans="We disagree.", when=None):
    return call(e, "respond", k, ans, who="manager", when=when)


def rule_start(e, k=1) -> int:
    c = e.c.error_claim(k)
    if c["no_texts"] or c["answered_at"]:
        return c["filed_at"]
    return c["filed_at"] + POLICY["response_window"] * 60


def rule(e, k=1, verdict="ERROR", text=None, when=None, who="ann", judge_raw=None, judge_re=JUDGE_RE):
    emocks(e, err_page(k=k) if text is None else text, verdict=verdict, judge_raw=judge_raw, judge_re=judge_re)
    if when is None:
        when = max(e.now, rule_start(e, k))
    return call(e, "rule", k, who=who, when=when)


def appeal(e, k=1, who="carol", statement="", when=None):
    a = APPEAL_BOND
    if claim_amt(e, who) < a:
        deposit(e, who, a - claim_amt(e, who), when=when)
    return call(e, "appeal", k, statement, who=who, when=when)


def rule_appeal(e, k=1, verdict="ERROR", text=None, when=None, who="ann", judge_raw=None):
    emocks(e, err_page(k=k) if text is None else text, verdict=verdict, judge_raw=judge_raw)
    return call(e, "rule_appeal", k, who=who, when=when)


def close_claim(e, k=1, when=None, who="ann"):
    c = e.c.error_claim(k)
    if when is None and c["status"] == "RULED":
        when = max(e.now, c["ruling"]["at"] + POLICY["appeal_window"] * 60)
    return call(e, "close_claim", k, who=who, when=when)


def worked_day(e):
    """Day 0: Bob buys 3,000,000 micro-shares at 1.0000. Day 1 (design section 8's
    worked example): Ann subscribes 5 GEN, Bob redeems 2,000,000 micro-shares,
    struck and settled at 1.0234. Returns day 1's settlement."""
    r = sub(e, "bob", 3 * G, when=cal(0)["cut_off"] - 60)
    assert r["ok"] is True and r["day"] == 0, r
    assert final(e, 0, "1.0000")["status"] == "FINAL"
    r = sub(e, "ann", 5 * G, when=cal(1)["cut_off"] - 60)
    assert r["ok"] is True and r["day"] == 1, r
    assert call(e, "redeem", 2_000_000, who="bob")["day"] == 1
    return final(e, 1, "1.0234")


def final(e, k, nav):
    r = strike(e, k, page(final_line(nav, k=k)))
    assert r["status"] == "STRUCK", r
    close(e, k)
    deliver(e)
    return call(e, "settle_next")
