"""The generated notice pages (tools/make_pages.py), read by the contract's own
rules at each moment of their day. The page is turned into text the way
Studio's text render does (scripts and styles dropped, tags taken out as
ReportReader measured); the page's switch script is applied in Python for the
reader's clock; the model's copy is an honest one. Then the recorded run's
five days are run through the contract end to end, with each page rendered
at the moment of each transaction."""

import base64
import json
import re
import sys
from pathlib import Path

import pytest

from tests.direct.common import (  # noqa: F401
    env, mod, accounts, make_env, terms, cal, isin_lines, G, T0, P, OFF, DEPLOY, fmt, iso,
    sub, red, reserve, call, deliver, settle, withdraw, claim, free, balanced, answer,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import make_pages  # noqa: E402

TPL = "https://nav-desk.brilliantnodes.com/notices/test/{k}-{date}.html"


def render(m, page_html: str, at: int, t0: int = T0, p: int = P) -> str:
    s = re.search(r"var NOTICE = (\{.*?\});\n", page_html)
    notice = json.loads(s.group(1))
    start = t0 + notice["k"] * p * 60
    pick = None
    for st in notice["states"]:
        if at >= start + st["from"] * 60:
            pick = st
    if pick:
        inner = base64.b64decode(pick["html"]).decode()
        page_html = re.sub(r'(?s)(<section id="notice">).*?(</section>)', lambda x: x.group(1) + "\n" + inner + "\n" + x.group(2), page_html)
    page_html = re.sub(r"(?s)<script>.*?</script>", "", page_html)
    page_html = re.sub(r"(?s)<style>.*?</style>", "", page_html)
    page_html = re.sub(r"(?s)<head>.*?</head>", "", page_html)
    text, _long = m._clean_page(m._html_text(page_html).replace("&#x27;", "'").replace("&quot;", '"'))
    return text


def T(m):
    problem, t = m._terms_problem(json.dumps(terms(url_template=TPL)), DEPLOY)
    assert problem == ""
    return t


def outcome(m, page_html, k, at):
    text = render(m, page_html, at)
    r = m._interpret(T(m), make_pages.day_date(k), text, m._glued_marks(page_html), {"lines": isin_lines(text)})
    return r["kind"] if r["kind"] != "NONE" else r["reason"], r


def expected_now(kind, a, a2, minute):
    if minute < make_pages.PUBLISH_MIN:
        return ("NOT_PUBLISHED", 0, 0)
    if kind == "final":
        return ("FINAL", a, 0)
    if kind == "suspended":
        return ("SUSPENDED", 0, 0)
    if kind == "est_final":
        return ("ESTIMATED", 0, 0) if minute < make_pages.EST_FINAL_MIN else ("FINAL", a2, 0)
    return ("FINAL", a, 0) if minute < make_pages.CORRECT_MIN else ("CORRECTED", a2, a)


@pytest.mark.parametrize("k", range(5))
def test_run_pages_at_every_moment(mod, k):
    pages = make_pages.build(make_pages.RUN_PLAN)
    kind, a, a2 = make_pages.RUN_PLAN[k]
    _dt, body = pages[k]
    for minute in (0, 1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 13, 14, 19):
        got, r = outcome(mod, body, k, T0 + k * P * 60 + minute * 60)
        want = expected_now(kind, a, a2, minute)
        assert (got, r["nav"], r["prev"]) == want, (k, minute, r)


def test_try_pages_special_day_rule_and_path(mod):
    plan = make_pages.try_plan(200)
    assert [make_pages.try_kind(k) for k in range(16)] == ["final", "final", "final", "est_final", "final", "corrected", "final", "suspended"] * 2
    for kind, a, a2 in plan:
        if kind == "est_final":
            assert a != a2
        if kind == "corrected":
            assert 0 < abs(a - a2) <= 9
        if kind in ("final", "est_final", "corrected"):
            assert 5000 <= (a2 or a) <= 20000
    pages = make_pages.build(plan)
    for k in list(range(0, 24)) + [99, 100, 101, 102, 103, 197, 198, 199]:
        kind, a, a2 = plan[k]
        for minute in (1, 3, 6, 9, 12):
            got, r = outcome(mod, pages[k][1], k, T0 + k * P * 60 + minute * 60)
            assert (got, r["nav"], r["prev"]) == expected_now(kind, a, a2, minute), (k, minute, r)


def test_try_pages_are_small(tmp_path):
    out = make_pages.write("t", make_pages.try_plan(300), tmp_path, "try")
    assert out["pages"] == 300 and out["bytes"] / 300 < 4500
    man = json.loads((tmp_path / "t" / "manifest.json").read_text())
    assert man["days"] == 300 and man["pages"][3]["kind"] == "est_final"


def test_the_static_page_shows_no_figure(mod):
    pages = make_pages.build(make_pages.RUN_PLAN)
    for k, (_dt, body) in pages.items():
        static = re.sub(r"(?s)<script>.*?</script>", "", body)
        assert "test GEN" not in static.split('<section id="notice">')[1].split("</section>")[0]
        got, _r = outcome(mod, body, k, T0 - 10**6)  # a reader with no t0 in the address sees the static page
        assert got == "NOT_PUBLISHED"


# ------------------------------------------------------------------ the recorded run, end to end in direct mode


def read_at(e, fn, k, pages, when):
    e.now = when
    text = render(MOD[0], pages[k][1], when)
    e.vm.clear_mocks()
    e.vm.mock_web(r"^https://nav-desk\.brilliantnodes\.com/notices/test/.*$", {"status": 200, "body": text})
    e.vm.mock_llm(r"(?s).*copy lines from a fund administrator.*", answer(isin_lines(text)))
    return call(e, fn, k, when=when)


MOD = []


def test_recorded_run_end_to_end(direct_vm, direct_deploy, accounts):
    """The four live cases of section 11 (and the seed day), with each page
    rendered at the moment of each transaction, as tools/live.py runs them."""
    e = make_env(direct_vm, direct_deploy, accounts, t=terms(url_template=TPL, min_subscription_wei=str(G), release_allowed=False, days=5))
    MOD[:] = [m for m in list(sys.modules.values()) if getattr(m, "NavDesk", None) is not None and hasattr(m, "_interpret")][:1]
    pages = make_pages.build(make_pages.RUN_PLAN)
    c = [cal(k) for k in range(5)]
    reserve(e, 3 * G, when=T0 - 1800)
    # day 0: Bob 3 GEN, Carol 2 GEN at 1.0198
    sub(e, "bob", 3 * G, when=T0 - 600)
    sub(e, "carol", 2 * G)
    assert read_at(e, "strike", 0, pages, c[0]["publish"] + 30)["status"] == "STRUCK"
    assert read_at(e, "confirm", 0, pages, c[0]["confirm_open"] + 30)["status"] == "STRUCK"
    call(e, "close", 0, when=c[0]["confirm_close"])
    # day 1: Ann 2 GEN; corrected in the window
    sub(e, "ann", 2 * G, when=c[0]["confirm_close"] + 10)
    deliver(e)
    s0 = settle(e)
    assert s0["nav"] == 10198 and s0["day"] == 0
    assert read_at(e, "strike", 1, pages, c[1]["publish"] + 30)["n1"] == 10210
    assert read_at(e, "confirm", 1, pages, c[1]["confirm_open"] + 30)["status"] == "STRUCK"  # before the correction: seen
    r = read_at(e, "confirm", 1, pages, c[1]["publish"] + 8 * 60 + 60 + 60)  # after +10 min: corrected
    assert (r["status"], r["nav"]) == ("FINAL", 10215)
    # day 2: the netting day, N = 1.0234
    sub(e, "ann", 5 * G, when=c[1]["confirm_close"] + 10)
    red(e, "bob", 2_000_000)
    deliver(e)
    assert settle(e)["nav"] == 10215
    a2 = read_at(e, "strike", 2, pages, c[2]["publish"] + 30)
    assert a2["n1"] == 10234
    call(e, "close", 2, when=c[2]["confirm_close"])
    # day 3: suspended
    sub(e, "carol", G, when=c[2]["confirm_close"] + 10)
    assert read_at(e, "strike", 3, pages, c[3]["publish"] + 30)["status"] == "SUSPENDED"
    # day 4: estimated, then final
    sub(e, "ann", G, when=c[3]["cut_off"] + 60)
    assert read_at(e, "strike", 4, pages, c[4]["publish"] + 60)["kind"] == "ESTIMATED"
    assert read_at(e, "strike", 4, pages, c[4]["publish"] + 4 * 60)["n1"] == 10241
    call(e, "close", 4, when=c[4]["confirm_close"])
    deliver(e)
    s2, s3, s4 = settle(e), settle(e), settle(e)
    assert (s2["day"], s3["day"], s4["day"]) == (2, 3, 4) and (s3["status"], s4["nav"]) == ("SUSPENDED", 10241)
    o2 = e.c.orders(2, 0)["orders"]
    assert (o2[0]["shares"], o2[0]["cost"], o2[0]["refund"]) == ("4885675", "4999999795000000000", "205000000000")
    assert o2[1]["payout"] == "2046800000000000000"
    for n in ("ann", "bob", "carol"):
        if claim(e, n):
            withdraw(e, n)
    t = balanced(e)
    assert t["credited"] == "0" and t["locked_subscriptions"] == "0"


@pytest.mark.parametrize("days", [5, 5000])
def test_the_tools_terms_deploy(direct_vm, direct_deploy, accounts, days):
    t = make_pages.contract_terms("try1", T0, 20, days)
    e = make_env(direct_vm, direct_deploy, accounts, t=t)
    got = e.c.calendar(days - 1)
    assert got["url"].startswith("https://nav-desk.brilliantnodes.com/notices/try1/") and got["url"].endswith(f".html?t0={T0}&p=20")
    assert got["url"].split("/")[-1].split("?")[0] == f"{days - 1}-{make_pages.day_date(days - 1)}.html"
    assert e.c.terms()["release_allowed"] is False


def test_switch_minutes_fall_strictly_inside_their_windows():
    o = make_pages.contract_terms("try1", T0, 20, 5)["offsets_minutes"]
    assert make_pages.PUBLISH_MIN == o["publish"]
    assert o["publish"] < make_pages.EST_FINAL_MIN < o["strike_close"]  # the estimate becomes final inside the strike window
    assert o["confirm_open"] < make_pages.CORRECT_MIN < o["confirm_close"]  # the correction comes inside the correction window
    assert o == OFF  # the tests' calendar is the tools' calendar
