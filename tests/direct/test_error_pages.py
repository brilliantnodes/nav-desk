"""The generated error notices (tools/make_error_pages.py), read by v2's own
reader (v1's rules plus R9) at each moment of their day, and admitted or
refused by the same checks file_claim applies after the reading. The page is
turned into text as Studio's text render does (tests/direct/test_pages.py's
render), the switch script applied in Python for the reader's clock, the
model's copy an honest one. The verdict itself is the validators' judgment and
is not mocked here: it is measured on Studio (design note section 13)."""

import json
import sys
from pathlib import Path

import pytest

from tests.direct.common_v2 import env2, mod2, accounts, terms2, policy, isin_lines, T0, P, DEPLOY  # noqa: F401
from tests.direct.test_pages import render

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import make_error_pages as mep  # noqa: E402
import make_pages as mp  # noqa: E402

TPL = "https://nav-desk.brilliantnodes.com/notices/test/{k}-{date}.html"
ETPL = "https://nav-desk.brilliantnodes.com/errors/test/{k}-{date}.html"


def T(m):
    problem, t = m._terms_problem(json.dumps(terms2(policy(error_url_template=ETPL), url_template=TPL)), DEPLOY)
    assert problem == "", problem
    return t


def read(m, body, k, at):
    """(reading, admission reason) as file_claim would see it."""
    t = T(m)
    text = render(m, body, at)
    r = m._interpret(t, mp.day_date(k), text, m._glued_marks(body), {"lines": isin_lines(text)})
    if r["kind"] == "CORRECTED":
        lines = m._lines(text)
        forms = m._date_forms(mp.day_date(k))
        nav_line = [ln for ln in lines if t["isin"] in m._isins(ln) and m._shows_date(ln, forms)][0]
        if m._other_figure(t, lines, nav_line):
            r = m._no("N_OTHER_FIGURE")
    return r


def admission(m, r, decided):
    if r["kind"] == "NONE":
        return r["reason"]
    if r["kind"] != "CORRECTED":
        return "N_NOT_CORRECTION"
    if r["prev"] != decided:
        return "NOT_DECIDED_NAV"
    if not m._material(r["prev"], r["nav"], 50):
        return "IMMATERIAL"
    return "ADMITTED"


def test_try_error_pages_at_every_moment(mod2):
    pages = mep.try_pages(48)
    seen = set()
    for k, (_dt, body, meta) in pages.items():
        start = T0 + k * P * 60
        before = read(mod2, body, k, start + (mep.ERROR_PUBLISH_MIN - 1) * 60)
        assert before["kind"] == "NONE" and before["reason"] == "NOT_PUBLISHED", (k, before)
        r = read(mod2, body, k, start + (mep.ERROR_PUBLISH_MIN + 1) * 60)
        if meta["case"] is None:
            assert r["reason"] == "NOT_PUBLISHED", (k, r)
            continue
        want = "IMMATERIAL" if k % 8 == 2 else "ADMITTED"
        assert admission(mod2, r, meta["decided"]) == want, (k, r, meta)
        assert (r["nav"], r["prev"]) == (meta["new"], meta["decided"])
        seen.add(k % 8)
    assert seen == {0, 1, 2, 4, 6}


def test_try_error_days_have_final_nav_notices(mod2):
    plan = mp.try_plan(48)
    for k, (_dt, _body, meta) in mep.try_pages(48).items():
        if meta["case"] is not None:
            assert plan[k][0] == "final" and meta["decided"] == plan[k][1]


@pytest.mark.parametrize("k", range(len(mep.RUN_CASES)))
def test_run_r2_error_pages(mod2, k):
    pages = mep.run_pages()
    _dt, body, meta = pages[k]
    start = T0 + k * P * 60
    r = read(mod2, body, k, start + (mep.ERROR_PUBLISH_MIN + 1) * 60)
    if meta["case"] is None:
        assert r["reason"] == "NOT_PUBLISHED"
        return
    want = "IMMATERIAL" if k == 7 else "ADMITTED"
    assert admission(mod2, r, meta["decided"]) == want, (k, r)
    if k == 8:  # the notice replaced after filing: a ruling would give N_CHANGED against the bound pair
        r2 = read(mod2, body, k, start + (mep.CHANGE_MIN + 1) * 60)
        assert r2["kind"] == "CORRECTED" and (r2["nav"], r2["prev"]) == (meta["changed_to"], meta["decided"]) and r2["nav"] != meta["new"]


def test_no_notice_names_its_own_verdict():
    for case, lines in mep.CAUSES.items():
        text = " ".join(lines).lower()
        for word in ("not an error", "is an error", "calculation error", "policy", "compensat"):
            assert word not in text, (case, word)


def test_contract_terms_v2_deploy(mod2):
    w = {"claim_window": 14400, "response_window": 3, "ruling_window": 20, "appeal_window": 16, "appeal_ruling_window": 20}
    t = mep.contract_terms_v2("try2", T0, 20, 5000, w, 10**18)
    problem, out = mod2._terms_problem(json.dumps(t), DEPLOY)
    assert problem == "" and out["error_policy"]["claim_window"] == 14400
    assert mep.POLICY_TEXT == out["error_policy"]["policy_text"]
