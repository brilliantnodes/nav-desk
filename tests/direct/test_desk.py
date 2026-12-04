"""NAV Desk: terms, the calendar and the clock, orders, the outcomes of design
section 7, settlement (section 8, exact to the wei against
model/worked_example.py), finality marks, the pool, withdrawals and the caps.
Pages and the model are mocked. Both invariants are checked after every step
by the helpers in common.py. Fictional fund and people; test GEN only."""

import json
import os
import time
from pathlib import Path

import pytest

from tests.direct.common import (  # noqa: F401
    env, mod, accounts, make_env, terms, page, final_line, corrected_line, suspended_line, estimated_line, isin_lines, long_date, cal, url,
    G, ISIN, CLASS, PREFIX, PREFIX_B, ADMIN, D0, T0, P, OFF, K, DEPLOY, URL_TPL, fmt, iso, ts,
    sub, red, reserve, call, mocks, strike, confirm, close, deliver, settle, withdraw, claim, free, final_day, seed_shares, balanced, answer,
)

TABLE = json.loads((Path(__file__).parent / "arith_table.json").read_text())


def nav_text(n: int, d: int) -> str:
    s = str(n).rjust(d + 1, "0")
    return s[:-d] + "." + s[-d:]


# ------------------------------------------------------------------ terms


def test_deploy_freezes_canonical_terms(env):
    t = env.c.terms()
    assert t["isin"] == ISIN and t["class_name"] == CLASS and t["manager"] == env.hex["manager"] and t["max_orders_per_day"] == 40
    assert t["t0"] == fmt(T0) and t["days"] == K and t["currency_label"] == "test GEN"
    c = env.c.calendar(3)
    want = cal(3)
    assert {k: c[k] for k in want} == want and c["url"] == url(3) and c["date"] == "2026-12-10"
    assert c["cut_off_utc"] == fmt(T0 + 3 * P * 60)
    with pytest.raises(Exception):
        env.c.calendar(K)
    balanced(env)


def bad(**over):
    return terms(**over)


TERM_REFUSALS = [
    (bad(isin="QZHRBLGB0A11"), "valid check digit"),
    (bad(isin="ZZHRBLGB0A11"), "QZ ISIN"),  # a valid check digit, but not QZ
    (bad(fund_name=""), "fund_name is required"),
    (bad(fund_name="A" * 81), "at most 80"),
    (bad(administrator="x{y}"), "plain text"),
    (bad(class_name="A Acc"), "start with 'Class'"),
    (bad(class_name="Class 2"), "start with 'Class'"),
    (bad(class_name="Class of A"), "start with 'Class'"),
    (bad(url_template="http://nav-desk.brilliantnodes.com/{k}-{date}"), "https://"),
    (bad(url_template="https://nav-desk.brilliantnodes.com/{k}"), "{k} and {date} once"),
    (bad(url_template="https://{k}.example.com/{date}"), "host must be fixed"),
    (bad(url_template="https://localhost/{k}/{date}"), "public host"),
    (bad(url_template="https://10.0.0.1/{k}/{date}"), "public host"),
    (bad(url_template="https://nav.example/{k}/{date}#x"), "must not contain #"),
    (bad(url_template="https://u@nav.example/{k}/{date}"), "user name"),
    (bad(url_template="https://nav.example/{k}/{date}/{x}"), "no braces"),
    (bad(number_format={"decimal_separator": ".", "thousands_separator": ".", "decimals": 4}), "thousands_separator"),
    (bad(number_format={"decimal_separator": ".", "thousands_separator": "'", "decimals": 4}), "thousands_separator"),
    (bad(number_format={"decimal_separator": ";", "thousands_separator": "", "decimals": 4}), "decimal_separator"),
    (bad(number_format={"decimal_separator": ".", "thousands_separator": "", "decimals": 1}), "decimals must be"),
    (bad(number_format={"decimal_separator": ".", "thousands_separator": "", "decimals": 7}), "decimals must be"),
    (bad(number_format={"decimal_separator": ".", "decimals": 4}), "number_format must have"),
    (bad(currency_label="GEN"), "currency_label"),
    (bad(dealing_date_0="7 December 2026"), "dealing_date_0"),
    (bad(t0=fmt(DEPLOY + 599)), "at least 10 minutes"),
    (bad(t0="2026-12-01"), "t0 must be"),
    (bad(period_minutes=9), "period_minutes"),
    (bad(offsets_minutes={"publish": 0, "strike_close": 8, "confirm_open": 8, "confirm_close": 14}), "offsets must satisfy"),
    (bad(offsets_minutes={"publish": 8, "strike_close": 8, "confirm_open": 8, "confirm_close": 14}), "offsets must satisfy"),
    (bad(offsets_minutes={"publish": 2, "strike_close": 9, "confirm_open": 8, "confirm_close": 14}), "offsets must satisfy"),
    (bad(offsets_minutes={"publish": 2, "strike_close": 8, "confirm_open": 14, "confirm_close": 14}), "offsets must satisfy"),
    (bad(offsets_minutes={"publish": 2, "strike_close": 8, "confirm_open": 8, "confirm_close": 141}), "offsets_minutes must be"),
    (bad(offsets_minutes={"publish": 2, "strike_close": 8, "confirm_open": 8}), "offsets_minutes must be"),
    (bad(days=0), "days must be"),
    (bad(days=20001), "days must be"),
    (bad(min_subscription_wei="0"), "min_subscription_wei"),
    (bad(min_subscription_wei="01"), "min_subscription_wei"),
    (bad(min_redemption_micro=0), "min_redemption_micro"),
    (bad(pool_floor_wei="-1"), "pool_floor_wei"),
    (bad(release_allowed="yes"), "release_allowed"),
    ({**terms(), "extra": 1}, "unknown field: extra"),
    ({k: v for k, v in terms().items() if k != "isin"}, "missing field: isin"),
]


@pytest.mark.parametrize("t,needle", TERM_REFUSALS)
def test_bad_terms_refuse_the_deploy(direct_vm, direct_deploy, accounts, t, needle):
    with pytest.raises(Exception) as ex:
        make_env(direct_vm, direct_deploy, accounts, t=t)
    assert needle in str(ex.value), str(ex.value)


def test_offsets_may_reach_seven_periods(direct_vm, direct_deploy, accounts):
    e = make_env(direct_vm, direct_deploy, accounts, t=terms(offsets_minutes={"publish": 1, "strike_close": 2, "confirm_open": 2, "confirm_close": 140}))
    assert e.c.calendar(0)["confirm_close"] == T0 + 140 * 60


# ------------------------------------------------------------------ the clock and the open day


def test_open_day_is_the_first_cut_off_ahead_of_the_clock(env):
    assert sub(env, "ann", G, when=T0 - 1)["day"] == 0
    assert sub(env, "bob", G, when=T0)["day"] == 1  # cut_off_0 = t0 is not ahead of a clock at t0
    assert sub(env, "carol", G, when=T0 + P * 60 - 1)["day"] == 1
    assert sub(env, "ann", G, when=T0 + P * 60)["day"] == 2


def test_the_clock_never_runs_back(env):
    assert sub(env, "ann", G, when=T0 + 5 * P * 60 + 1)["day"] == 6
    r = sub(env, "bob", G, when=T0 - 3600)  # a transaction stamped earlier still goes to the open day of the stored clock
    assert r["day"] == 6
    assert env.c.open_day()["open_day"] == 6
    assert sub(env, "carol", G, when=cal(6)["strike_close"] + 1)["day"] == 7  # a later stamp moves the clock ...
    assert call(env, "close", 6, when=T0)["status"] == "UNDECIDED"  # ... and an earlier-stamped close still sees the moved clock


def test_no_open_day_after_the_last_cut_off(direct_vm, direct_deploy, accounts):
    e = make_env(direct_vm, direct_deploy, accounts, t=terms(days=2))
    seed_shares(e, "bob", 2 * 10**12, k=0)
    r = sub(e, "ann", G, when=T0 + 2 * P * 60)
    assert r["ok"] is False and "no dealing day is open" in r["error"] and r["refunded"] == str(G)
    assert claim(e, "ann") == G
    with pytest.raises(Exception, match="shares are frozen"):
        red(e, "bob", 100000)
    assert e.c.open_day()["open_day"] == -1


# ------------------------------------------------------------------ orders


def test_subscription_refusals_credit_the_value_back(direct_vm, direct_deploy, accounts):
    e = make_env(direct_vm, direct_deploy, accounts, t=terms(min_subscription_wei=str(G)))
    r = sub(e, "ann", G - 1, when=T0 - 600)
    assert r["ok"] is False and "minimum subscription" in r["error"] and claim(e, "ann") == G - 1
    assert sub(e, "ann", G)["ok"] is True
    r = sub(e, "ann", 2 * G)
    assert r["ok"] is False and "one subscription per investor per day" in r["error"]
    assert claim(e, "ann") == 3 * G - 1
    r = sub(e, "bob", 0)
    assert r["ok"] is False
    w = withdraw(e, "ann")
    assert w["amount"] == str(3 * G - 1) and e.sent[-1] == (e.hex["ann"], 3 * G - 1)
    t = balanced(e)
    assert t["locked_subscriptions"] == str(G) and t["credited"] == "0"


def test_redemption_rules(env):
    seed_shares(env, "bob", 3 * G)  # 3 shares at 1.0000
    assert free(env, "bob") == 3_000_000
    with pytest.raises(Exception, match="minimum redemption"):
        red(env, "bob", 99_999)
    with pytest.raises(Exception, match="free micro-shares"):
        red(env, "bob", 3_000_001)
    with pytest.raises(Exception, match="free micro-shares"):
        red(env, "ann", 100_000)
    r = red(env, "bob", 2_000_000)
    assert r["ok"] is True and r["day"] == 1
    assert env.c.holdings(env.hex["bob"]) == {"free": "1000000", "locked": "2000000", "claimable": "0"}
    with pytest.raises(Exception, match="one redemption per investor per day"):
        red(env, "bob", 100_000)
    assert sub(env, "bob", G)["ok"] is True  # a subscription and a redemption on the same day are allowed
    with pytest.raises(Exception, match="whole number"):
        red(env, "bob", "100000")


def test_day_holds_at_most_40_orders(direct_vm, direct_deploy, accounts):
    from gltest.direct.loader import create_address
    extra = {f"inv{i}": create_address(f"inv{i}") for i in range(41)}
    e = make_env(direct_vm, direct_deploy, {**accounts, **extra})
    for i in range(40):
        assert sub(e, f"inv{i}", G, when=T0 - 600)["ok"] is True
    r = sub(e, "inv40", G)
    assert r["ok"] is False and "full (40 orders)" in r["error"] and claim(e, "inv40") == G
    assert e.c.day(0)["orders"] == 40
    assert len(e.c.orders(0, 0)["orders"]) == 20 and len(e.c.orders(0, 1)["orders"]) == 20 and e.c.orders(0, 2)["orders"] == []
    assert sub(e, "inv40", G, when=T0)["day"] == 1  # the next day is open after the cut-off


# ------------------------------------------------------------------ windows


def test_strike_window_edges(env):
    sub(env, "ann", G, when=T0 - 60)
    c = cal(0)
    with pytest.raises(Exception, match="published from"):
        strike(env, 0, when=c["publish"] - 1)
    r = strike(env, 0, text=page(estimated_line(k=0)), when=c["publish"])  # opens exactly at the publish time
    assert r["kind"] == "ESTIMATED" and r["status"] == "OPEN"
    r = strike(env, 0, when=c["strike_close"] - 1)
    assert r["status"] == "STRUCK"
    with pytest.raises(Exception, match="not OPEN"):
        strike(env, 0, when=c["strike_close"] - 1)


def test_strike_after_its_window_and_close_to_undecided(env):
    sub(env, "ann", G, when=T0 - 60)
    c = cal(0)
    with pytest.raises(Exception, match="too early"):
        call(env, "close", 0, when=c["strike_close"] - 1)
    with pytest.raises(Exception, match="strike window closed"):
        strike(env, 0, when=c["strike_close"])
    r = call(env, "close", 0, when=c["strike_close"])
    assert r["status"] == "UNDECIDED"
    with pytest.raises(Exception, match="already UNDECIDED"):
        call(env, "close", 0)


def test_confirm_window_edges(env):
    sub(env, "ann", G, when=T0 - 60)
    c = cal(0)
    strike(env, 0, when=c["publish"])
    with pytest.raises(Exception, match="correction window opens"):
        confirm(env, 0, when=c["confirm_open"] - 1)
    assert confirm(env, 0, when=c["confirm_open"])["status"] == "STRUCK"
    with pytest.raises(Exception, match="too early"):
        call(env, "close", 0, when=c["confirm_close"] - 1)
    assert confirm(env, 0, when=c["confirm_close"] - 1)["status"] == "STRUCK"
    with pytest.raises(Exception, match="correction window closed"):
        confirm(env, 0, when=c["confirm_close"])
    assert call(env, "close", 0, when=c["confirm_close"])["status"] == "FINAL"
    d = env.c.day(0)
    assert d["seen"] == 2 and d["decided"]["nav"] == 10234


def test_strike_and_confirm_need_a_day_with_orders(env):
    with pytest.raises(Exception, match="no orders"):
        strike(env, 0)
    with pytest.raises(Exception, match="no orders"):
        call(env, "close", 0, when=cal(0)["strike_close"])
    assert env.c.day(3)["status"] == "NO_ORDERS"
    sub(env, "ann", G, when=T0 - 60)
    with pytest.raises(Exception, match="not STRUCK"):
        confirm(env, 0)


# ------------------------------------------------------------------ outcomes of section 7


def day_with(env, k=0, who="ann", value=G):
    r = sub(env, who, value, when=cal(k)["cut_off"] - 60)
    assert r["ok"] and r["day"] == k, r


def test_strike_outcomes(env):
    day_with(env, 0)
    r = strike(env, 0, page(), when=cal(0)["publish"] + 1)
    assert r["status"] == "OPEN" and r["reason"] in ("NOT_PUBLISHED", "N_WRONG_PAGE")
    r = strike(env, 0, page(estimated_line()))
    assert (r["kind"], r["status"]) == ("ESTIMATED", "OPEN")
    r = strike(env, 0, page(corrected_line("1.0241", "1.0234")))
    assert (r["status"], r["n1"]) == ("STRUCK", 10241)
    d = env.c.day(0)
    assert d["struck"]["prev"] == 10234 and d["struck"]["via"] == "CORRECTED" and d["struck"]["corrections"] == 1
    assert d["attempt_count"] == 3 and [a["kind"] for a in d["attempts"]] == ["NONE", "ESTIMATED", "CORRECTED"]
    day_with(env, 1)
    r = strike(env, 1, page(suspended_line(k=1)))
    assert r["status"] == "SUSPENDED" and env.c.day(1)["decided"]["status"] == "SUSPENDED"


@pytest.mark.parametrize("text,status,nav", [
    (page(final_line("1.0234")), "STRUCK", None),  # the same NAV seen again
    (page(corrected_line("1.0234", "1.0230")), "STRUCK", None),  # a correction whose new figure is the struck one
    (page(corrected_line("1.0241", "1.0234")), "FINAL", 10241),  # a correction of the struck figure: re-priced
    (page(suspended_line()), "SUSPENDED", 0),
    (page(final_line("1.0240")), "CONFLICT", 0),  # another figure
    (page(corrected_line("1.0241", "1.0200")), "CONFLICT", 0),  # a correction of another figure
    (page(estimated_line("1.0234")), "CONFLICT", 0),
    (page(final_line("1.0234"), f"{long_date(0)}: pending review"), "STRUCK", None),  # no reading: nothing
    ("", "STRUCK", None),  # page down: nothing (taking the page down cannot claw a NAV back)
])
def test_confirm_outcomes(env, text, status, nav):
    day_with(env, 0)
    strike(env, 0)
    r = confirm(env, 0, text)
    assert r["status"] == status, r
    d = env.c.day(0)
    if nav is not None:
        assert d["decided"]["nav"] == nav and d["status"] == status
    else:
        assert d["decided"] is None


def test_one_correction_per_day(env):
    day_with(env, 0)
    strike(env, 0, page(corrected_line("1.0241", "1.0234")))
    r = confirm(env, 0, page(corrected_line("1.0250", "1.0241")))
    assert r["status"] == "CONFLICT" and "second correction" in env.c.day(0)["decided"]["why"]


def test_a_correction_ends_the_window(env):
    day_with(env, 0)
    strike(env, 0)
    assert confirm(env, 0, page(corrected_line("1.0241", "1.0234")))["status"] == "FINAL"
    with pytest.raises(Exception, match="not STRUCK"):
        confirm(env, 0, page(final_line("1.0300")))
    with pytest.raises(Exception, match="already FINAL"):
        call(env, "close", 0, when=cal(0)["confirm_close"])


def test_whoever_calls_first_cannot_choose(env):
    """The reading is a function of the page: the same page gives the same
    result whoever sends it, and every validator recomputes it."""
    day_with(env, 0)
    a = strike(env, 0, who="ann")
    day_with(env, 1)
    b = strike(env, 1, page(final_line(k=1)), who="bob")
    assert (a["kind"], a["nav"]) == (b["kind"], b["nav"])


# ------------------------------------------------------------------ consensus


def test_validator_agrees_only_with_the_same_page(env):
    day_with(env, 0)
    text = page(final_line("1.0234"))
    strike(env, 0, text)
    mocks(env, text)
    assert env.vm.run_validator() is True
    mocks(env, page(final_line("1.0235")))  # the page changed between the leader's render and this validator's
    assert env.vm.run_validator() is False
    mocks(env, text)
    forged = {"kind": "FINAL", "reason": "", "nav": 10235, "prev": 0, "date": "2026-12-07"}
    assert env.vm.run_validator(leader_result=forged) is False
    assert env.vm.run_validator(leader_result={"kind": "FINAL", "nav": 10234}) is False
    assert env.vm.run_validator(leader_error=Exception("boom")) is False


def test_page_switched_between_send_and_render(env):
    """A strike sent while the notice still showed an estimate, rendered after
    it switched to the final figure: what binds is what the validators render;
    the timestamp only gates the window."""
    day_with(env, 0)
    r = strike(env, 0, page(final_line("1.0234")), when=cal(0)["publish"] + 5)
    assert (r["status"], r["n1"]) == ("STRUCK", 10234)
    day_with(env, 1)
    r = strike(env, 1, page(estimated_line("1.0300", k=1)), when=cal(1)["publish"] + 5)  # sent after the switch, rendered before it
    assert r["status"] == "OPEN"
    mocks(env, page(final_line("1.0301", k=1)))
    assert env.vm.run_validator() is False  # a validator that rendered after the switch disagrees: no consensus on that round


def test_model_copy_is_checked_in_the_contract(env):
    day_with(env, 0)
    text = page(final_line("1.0234"))
    r = strike(env, 0, text, ans=answer([final_line("1.5000")]))
    assert (r["kind"], r["reason"], r["status"]) == ("NONE", "N_INCOMPLETE", "OPEN")
    r = strike(env, 0, text, ans="not json at all")
    assert r["reason"] == "N_INCOMPLETE"
    r = strike(env, 0, text, ans="Here is the form: " + answer(isin_lines(text), wrap=False))  # the JSON object is cut out of the answer
    assert r["status"] == "STRUCK"


def test_too_long_page_is_refused(env):
    day_with(env, 0)
    r = strike(env, 0, page(final_line()) + "x" * 20001)
    assert r["reason"] == "N_TOO_LONG" and r["status"] == "OPEN"


# ------------------------------------------------------------------ settlement, exact


def set_pool(e, target):
    cur = int(e.c.pool()["pool"])
    if target > cur:
        assert reserve(e, target - cur)["ok"] is True
    elif target < cur:
        call(e, "release", cur - target, who="manager")
        withdraw(e, "manager")
    assert int(e.c.pool()["pool"]) == target


@pytest.mark.parametrize("row", TABLE, ids=[r["case"] for r in TABLE])
def test_settlement_matches_the_model_to_the_wei(direct_vm, direct_deploy, accounts, row):
    from gltest.direct.loader import create_address
    d = row["decimals"]
    e = make_env(direct_vm, direct_deploy, {**accounts, "dave": create_address("dave")},
                 t=terms(number_format={"decimal_separator": ".", "thousands_separator": "", "decimals": d}))
    seeds = {r["who"]: int(r["shares"]) for r in row["redemptions"]}
    for who, s in seeds.items():  # day 0 at NAV 1 exactly: q = 10**12, so s shares cost s * 10**12
        assert sub(e, who, s * 10**12, when=T0 - 600)["ok"] is True
    if seeds:
        final_day(e, 0, nav_text(10**d, d))
        for who, s in seeds.items():
            assert free(e, who) == s
        k = 1
    else:
        k = 0
    set_pool(e, int(row["pool_before"]))
    for s in row["subscriptions"]:
        assert sub(e, s["who"], int(s["amount"]), when=cal(k)["cut_off"] - 60)["day"] == k
    for s in row["redemptions"]:
        assert red(e, s["who"], int(s["shares"]))["day"] == k
    before = {n: claim(e, n) for n in e.acc}
    r = final_day(e, k, nav_text(row["nav"], d))
    assert r["q"] == row["q"] and r["cost_total"] == row["cost_total"] and r["payout_total"] == row["payout_total"]
    assert r["funded"] == row["funded"] and r["unfunded"] == (not row["funded"]) and r["pool_after"] == row["pool_after"]
    orders = e.c.orders(k, 0)["orders"]
    subs = [o for o in orders if o["side"] == "S"]
    reds = [o for o in orders if o["side"] == "R"]
    for o, want in zip(subs, row["subscriptions"]):
        assert (o["who"], o["amount"], o["result"], o["shares"], o["cost"], o["refund"]) == \
               (e.hex[want["who"]], want["amount"], want["result"], want["shares"], want["cost"], want["refund"])
    for o, want in zip(reds, row["redemptions"]):
        assert (o["who"], o["amount"], o["result"], o["payout"]) == (e.hex[want["who"]], want["shares"], want["result"], want["payout"])
    got = {n: claim(e, n) - before[n] for n in e.acc}
    want = {}
    for s in row["subscriptions"]:
        want[s["who"]] = want.get(s["who"], 0) + int(s["refund"])
    for s in row["redemptions"]:
        want[s["who"]] = want.get(s["who"], 0) + int(s["payout"])
    assert {n: v for n, v in got.items() if v} == {n: v for n, v in want.items() if v}
    for s in row["subscriptions"]:
        assert free(e, s["who"]) >= int(s["shares"])
    for s in row["redemptions"]:
        h = e.c.holdings(e.hex[s["who"]])
        assert h["locked"] == "0" and int(h["free"]) == (0 if s["result"] == "FILLED" else int(s["shares"])) + sum(
            int(x["shares"]) for x in row["subscriptions"] if x["who"] == s["who"])
    for n in e.acc:
        if claim(e, n):
            withdraw(e, n)
    t = balanced(e)
    assert t["credited"] == "0" and t["locked_subscriptions"] == "0" and t["pool"] == row["pool_after"]


def test_worked_example_netting_day(env):
    """Design section 8: Ann subscribes 5 GEN, Bob redeems 2,000,000 micro-shares (from an earlier day), N = 1.0234."""
    seed_shares(env, "bob", 3 * G)
    reserve(env, 3 * G - int(env.c.pool()["pool"]))
    sub(env, "ann", 5 * G, when=cal(1)["cut_off"] - 60)
    red(env, "bob", 2_000_000)
    r = final_day(env, 1, "1.0234")
    assert r["q"] == "1023400000000" and r["pool_after"] == str(3 * G + 4_999_999_795_000_000_000 - 2_046_800_000_000_000_000)
    assert free(env, "ann") == 4_885_675 and claim(env, "ann") == 205_000_000_000
    assert claim(env, "bob") == 2_046_800_000_000_000_000 and free(env, "bob") == 1_000_000
    t = balanced(env)
    assert t["total_shares"] == str(4_885_675 + 1_000_000)


@pytest.mark.parametrize("ending", ["SUSPENDED", "CONFLICT", "UNDECIDED"])
def test_refunded_days_return_everything(env, ending):
    seed_shares(env, "bob", 3 * G)
    pool0 = int(env.c.pool()["pool"])
    sub(env, "ann", 5 * G, when=cal(1)["cut_off"] - 60)
    sub(env, "carol", G)
    red(env, "bob", 2_000_000)
    if ending == "SUSPENDED":
        strike(env, 1, page(suspended_line(k=1)))
    elif ending == "CONFLICT":
        strike(env, 1, page(final_line("1.0234", k=1)))
        confirm(env, 1, page(final_line("1.0299", k=1)))
    else:
        call(env, "close", 1, when=cal(1)["strike_close"])
    deliver(env)
    r = settle(env)
    assert r["status"] == ending and r["pool_after"] == str(pool0)
    assert claim(env, "ann") == 5 * G and claim(env, "carol") == G and free(env, "bob") == 3_000_000 and free(env, "ann") == 0
    assert [o["result"] for o in env.c.orders(1, 0)["orders"]] == ["REFUNDED", "REFUNDED", "RETURNED"]
    for n in ("ann", "carol"):
        withdraw(env, n)
    balanced(env)


def test_unfunded_day_fills_subscriptions_and_returns_redemptions(env):
    seed_shares(env, "bob", 3 * G)
    set_pool(env, 0)
    sub(env, "ann", G // 2, when=cal(1)["cut_off"] - 60)
    red(env, "bob", 1_000_000)
    r = final_day(env, 1, "1.0000")
    assert r["funded"] is False and r["unfunded"] is True and r["pool_after"] == str(G // 2)
    assert free(env, "bob") == 3_000_000 and claim(env, "bob") == 0 and free(env, "ann") == 500_000
    assert env.c.day(1)["unfunded"] is True


def test_redemption_paid_from_the_pool_alone(env):
    seed_shares(env, "bob", 3 * G)
    pool0 = int(env.c.pool()["pool"])
    red(env, "bob", 3_000_000, when=cal(1)["cut_off"] - 60)
    r = final_day(env, 1, "1.0000")
    assert r["funded"] is True and r["pool_after"] == str(pool0 - 3 * 10**18) and claim(env, "bob") == 3 * G
    t = balanced(env)
    assert t["total_shares"] == "0"


# ------------------------------------------------------------------ finality and order


def test_settle_waits_for_both_finality_marks(env):
    day_with(env, 0)
    strike(env, 0)
    close(env, 0)
    with pytest.raises(Exception, match="finality mark"):
        settle(env)
    msgs = list(env.msgs)
    assert len(msgs) == 2
    env.msgs[:] = msgs[1:]  # the strike's mark is lost; only the decision's arrives
    deliver(env)
    with pytest.raises(Exception, match="finality mark"):
        settle(env)
    r = call(env, "remark", 0)
    assert r["posted"] == ["strike"]
    deliver(env)
    assert call(env, "remark", 0)["posted"] == []
    assert settle(env)["status"] == "FINAL"
    with pytest.raises(Exception, match="nothing to settle"):
        settle(env)


def test_mark_final_only_from_the_contract_and_only_with_the_hash(env, mod):
    day_with(env, 0)
    strike(env, 0)
    close(env, 0)
    with pytest.raises(Exception, match="only this contract"):
        call(env, "mark_final", 0, "decision", "x")
    msgs = list(env.msgs)
    del env.msgs[:]
    env.vm.sender = env.vm._contract_address
    assert env.c.mark_final(0, "decision", "0" * 64)["ok"] is False
    assert env.c.mark_final(0, "other", "0" * 64)["ok"] is False
    assert env.c.mark_final(0, "strike", "0" * 64)["ok"] is False
    env.msgs[:] = msgs
    out = deliver(env)
    assert [o[1]["ok"] for o in out] == [True, True]
    env.msgs[:] = msgs  # the same messages again (a repeated delivery): nothing changes
    out = deliver(env)
    assert [o[1]["ok"] for o in out] == [False, False]


def test_days_settle_in_order(env):
    day_with(env, 0)
    day_with(env, 1)
    strike(env, 1, page(final_line(k=1)))
    close(env, 1)
    deliver(env)
    with pytest.raises(Exception, match="day 0 is OPEN"):
        settle(env)
    call(env, "close", 0)
    deliver(env)
    assert settle(env)["day"] == 0 and settle(env)["day"] == 1
    assert env.c.days_with_orders()["days"] == [0, 1]


def test_remark_before_a_decision(env):
    day_with(env, 0)
    with pytest.raises(Exception, match="not struck or decided"):
        call(env, "remark", 0)


# ------------------------------------------------------------------ the pool


def test_post_reserve_and_release(direct_vm, direct_deploy, accounts):
    e = make_env(direct_vm, direct_deploy, accounts, t=terms(pool_floor_wei=str(2 * G)))
    r = reserve(e, G, who="ann")
    assert r["ok"] is False and claim(e, "ann") == G
    assert reserve(e, 0)["ok"] is False
    assert reserve(e, 5 * G)["ok"] is True
    with pytest.raises(Exception, match="only the manager"):
        call(e, "release", G, who="ann")
    with pytest.raises(Exception, match="below its floor"):
        call(e, "release", 3 * G + 1, who="manager")
    with pytest.raises(Exception, match="below its floor"):
        call(e, "release", 0, who="manager")
    sub(e, "ann", G, when=T0 - 60)
    call(e, "release", G, who="manager")  # day 0 is before its cut-off: allowed
    with pytest.raises(Exception, match="past its cut-off and not settled"):
        call(e, "release", G, who="manager", when=T0)
    call(e, "close", 0, when=cal(0)["strike_close"])
    deliver(e)
    settle(e)
    assert call(e, "release", 2 * G, who="manager")["pool"] == str(2 * G)
    assert claim(e, "manager") == 3 * G
    withdraw(e, "manager", G)
    assert claim(e, "manager") == 2 * G
    withdraw(e, "manager")
    balanced(e)


def test_release_disabled(direct_vm, direct_deploy, accounts):
    e = make_env(direct_vm, direct_deploy, accounts, t=terms(release_allowed=False))
    reserve(e, G)
    with pytest.raises(Exception, match="do not allow"):
        call(e, "release", 1, who="manager")


def test_release_of_the_whole_pool_after_the_last_day(direct_vm, direct_deploy, accounts):
    e = make_env(direct_vm, direct_deploy, accounts, t=terms(days=2, release_allowed=False, pool_floor_wei=str(G)))
    reserve(e, 4 * G)
    sub(e, "ann", G, when=T0 - 60)
    call(e, "close", 0, when=cal(0)["strike_close"])
    deliver(e)
    with pytest.raises(Exception, match="do not allow"):
        call(e, "release", G, who="manager", when=cal(1)["confirm_close"] - 1)  # the last day's window is still open
    with pytest.raises(Exception, match="do not allow"):
        call(e, "release", G, who="manager", when=cal(1)["confirm_close"])  # day 0 not settled yet
    settle(e)
    with pytest.raises(Exception, match="only the manager"):
        call(e, "release", G, who="ann")
    with pytest.raises(Exception, match="amount must be 1 to"):
        call(e, "release", 4 * G + 1, who="manager")
    r = call(e, "release", 4 * G, who="manager")  # the whole pool, below the floor and with release disabled
    assert r["wound_down"] is True and r["pool"] == "0" and claim(e, "manager") == 4 * G
    withdraw(e, "manager")
    withdraw(e, "ann")
    t = balanced(e)
    assert t["pool"] == "0" and t["credited"] == "0"


def test_no_release_while_the_open_day_holds_redemptions(env):
    seed_shares(env, "bob", 3 * G)
    reserve(env, 2 * G)
    red(env, "bob", 1_000_000, when=cal(1)["cut_off"] - 120)
    with pytest.raises(Exception, match="holds redemption orders"):
        call(env, "release", G, who="manager")
    with pytest.raises(Exception, match="past its cut-off"):
        call(env, "release", G, who="manager", when=cal(1)["cut_off"] + 1)  # day 1 past its cut-off, unsettled
    final_day(env, 1, "1.0000")
    sub(env, "ann", G)  # day 2 holds only a subscription
    assert call(env, "release", G, who="manager")["ok"] is True


def test_withdraw_rules(env):
    with pytest.raises(Exception, match="nothing to withdraw"):
        withdraw(env, "ann")
    sub(env, "ann", G, when=T0 - 60)
    sub(env, "ann", G)  # refused: credited back
    with pytest.raises(Exception, match="amount must be"):
        withdraw(env, "ann", G + 1)
    with pytest.raises(Exception, match="whole number"):
        withdraw(env, "ann", "1")
    assert withdraw(env, "ann", 1)["left"] == str(G - 1)
    assert withdraw(env, "ann")["amount"] == str(G - 1)
    assert sum(v for _a, v in env.sent) == G
    with pytest.raises(Exception, match="nothing to withdraw"):
        withdraw(env, "ann")


# ------------------------------------------------------------------ the full day, measured


def test_a_full_40_order_day_settles_in_one_transaction(direct_vm, direct_deploy, accounts, capsys):
    from gltest.direct.loader import create_address
    extra = {f"inv{i}": create_address(f"inv{i}") for i in range(40)}
    e = make_env(direct_vm, direct_deploy, {**accounts, **extra})
    for i in range(20, 40):
        assert sub(e, f"inv{i}", 2 * G + i, when=T0 - 600)["ok"] is True
    final_day(e, 0, "1.0000")
    reserve(e, 10 * G)
    for i in range(20):
        sub(e, f"inv{i}", G + 7 * i, when=cal(1)["cut_off"] - 60)
    for i in range(20, 40):
        red(e, f"inv{i}", 1_000_000 + i)
    assert e.c.day(1)["orders"] == 40
    strike(e, 1, page(final_line("1.0234", k=1)))
    close(e, 1)
    deliver(e)
    e.vm.warp(iso(e.now))
    e.vm.sender = e.acc["carol"]
    t0 = time.perf_counter()
    r = e.c.settle_next()
    ms = (time.perf_counter() - t0) * 1000
    balanced(e)
    assert r["orders"] == 40 and r["funded"] is True
    assert all(o["result"] == "FILLED" for p in (0, 1) for o in e.c.orders(1, p)["orders"])
    with capsys.disabled():
        print(f"\n  full 40-order day: settle_next ran in {ms:.0f} ms (direct mode)")
    which = __import__("os").environ.get("ND_CONTRACT", "contracts/nav_desk.py")
    if which not in ("contracts/nav_desk.py", "bradbury/build/nav_desk.py"):
        return  # a mutant: nothing recorded
    out = Path(__file__).resolve().parents[2] / "examples" / f"full-day-settle-{'v06' if 'bradbury' in which else 'v02'}.json"
    if os.environ.get("ND_WRITE_TIMING"):  # only when asked, so a test run leaves the tree clean
        out.write_text(json.dumps({"orders": 40, "subscriptions": 20, "redemptions": 20, "settle_ms_direct_mode": round(ms, 1),
                                   "genvm": "v0.6.0-rc17" if "bradbury" in which else "v0.2 (Studio)",
                                   "note": "one settle_next transaction, wall-clock time in direct mode (direct mode does not meter gas)"}, indent=1) + "\n")


# ------------------------------------------------------------------ the recorded-run cases, in direct mode


def test_estimated_then_final_day(env):
    day_with(env, 0, value=2 * G)
    r = strike(env, 0, page(estimated_line("1.0230")), when=cal(0)["publish"] + 60)
    assert (r["kind"], r["status"]) == ("ESTIMATED", "OPEN")
    r = strike(env, 0, page(final_line("1.0234")), when=cal(0)["publish"] + 240)
    assert (r["status"], r["n1"]) == ("STRUCK", 10234)
    assert confirm(env, 0, page(final_line("1.0234")))["status"] == "STRUCK"
    close(env, 0)
    deliver(env)
    r = settle(env)
    assert r["nav"] == 10234 and free(env, "ann") == 2 * G // 1_023_400_000_000


def test_corrected_day_is_repriced(env):
    day_with(env, 0, value=5 * G)
    strike(env, 0, page(final_line("1.0210")))
    assert confirm(env, 0, page(final_line("1.0210")))["status"] == "STRUCK"
    r = confirm(env, 0, page(corrected_line("1.0215", "1.0210")), when=cal(0)["confirm_open"] + 120)
    assert (r["status"], r["nav"]) == ("FINAL", 10215)
    deliver(env)
    r = settle(env)
    q = 10215 * 10**8
    assert r["q"] == str(q) and free(env, "ann") == 5 * G // q and claim(env, "ann") == 5 * G - (5 * G // q) * q
    d = env.c.day(0)
    assert d["correction"]["from"] == 10210 and d["correction"]["to"] == 10215 and d["seen"] == 1


def test_overlapping_windows(direct_vm, direct_deploy, accounts):
    """With a correction window longer than the period, day 1 can be struck and
    closed while day 0 is still in its window; settlement still goes in order."""
    off = {"publish": 2, "strike_close": 8, "confirm_open": 8, "confirm_close": 50}
    e = make_env(direct_vm, direct_deploy, accounts, t=terms(offsets_minutes=off))
    c0, c1 = cal(0, off=off), cal(1, off=off)
    assert sub(e, "ann", G, when=c0["cut_off"] - 60)["day"] == 0
    strike(e, 0, when=c0["publish"] + 30)
    assert sub(e, "bob", G, when=c1["cut_off"] - 60)["day"] == 1
    strike(e, 1, page(final_line(k=1)), when=c1["publish"] + 30)
    assert confirm(e, 0, when=c1["publish"] + 60)["status"] == "STRUCK"  # day 0's window still open after day 1's strike
    assert c1["confirm_close"] > c0["confirm_close"] > c1["publish"]
    with pytest.raises(Exception, match="too early"):
        call(e, "close", 1, when=c0["confirm_close"] - 1)
    call(e, "close", 0, when=c0["confirm_close"])
    call(e, "close", 1, when=c1["confirm_close"])
    deliver(e)
    assert settle(e)["day"] == 0 and settle(e)["day"] == 1


def test_attempts_kept_are_capped(env):
    day_with(env, 0)
    for i in range(21):
        r = strike(env, 0, page(estimated_line()), when=cal(0)["publish"] + 10 + i)
        assert r["status"] == "OPEN"
    d = env.c.day(0)
    assert d["attempt_count"] == 21 and len(d["attempts"]) == 20 and env.c.totals()["readings"] == 21


def test_struck_by_a_correction_closes_at_the_corrected_nav(env):
    day_with(env, 0, value=5 * G)
    strike(env, 0, page(corrected_line("1.0241", "1.0234")))
    close(env, 0)
    deliver(env)
    r = settle(env)
    assert r["nav"] == 10241 and r["q"] == str(10241 * 10**8)
