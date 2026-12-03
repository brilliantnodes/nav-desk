#!/usr/bin/env python3
"""Write NAV Desk v2's fictional NAV error notices (design note v4, section 11).

    python3 tools/make_error_pages.py try <tag> --days K [--out pages-errors]   the try contract (k mod 8 decides the case)
    python3 tools/make_error_pages.py run <tag> [--out pages-errors]            the recorded run r2 (one case per day)
    python3 tools/make_error_pages.py run-notices <tag> [--out pages]          r2's NAV notices (plain final figures)

Pages go to <out>/<tag>/<k>-<date>.html, served at
  https://nav-desk.brilliantnodes.com/errors/<tag>/<k>-<date>.html
and the contract's error_url_template is
  https://nav-desk.brilliantnodes.com/errors/<tag>/{k}-{date}.html?t0=<unix>&p=<period minutes>
Like the NAV notices (tools/make_pages.py), a page reads t0 and p from its own
address and shows the notice of the moment: "no error notice" until the day's
correction window has closed plus two minutes; then the error notice; the
"changed" case of r2 replaces it once more, with another corrected figure.

Every notice is written so that v2's reader admits it (design note section 7.1):
the dealing date and the ISIN stand only on the corrected NAV line (v1's
CORRECTED template); the cause is told in words on lines that print neither the
dealing date nor any figure in the fund's format (rule R9). The causes are
stated as facts, with their timing against the valuation point, so that the
validators apply the policy's timing test themselves; no notice names its own
verdict.

The corrected figures correct the NAV the day was decided at, which the NAV
notices of the same tag publish (tools/make_pages.py, same plan), downwards, so
that the day's subscribers are owed.

Everything is fictional (Harbourline Global Balanced Fund, Corvane Fund
Administration Ltd). 1 test GEN stands for 1 unit of the fund's currency.
"""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_pages as mp  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://nav-desk.brilliantnodes.com/errors"
CONFIRM_CLOSE_MIN = 14  # tools/make_pages.contract_terms
ERROR_PUBLISH_MIN = CONFIRM_CLOSE_MIN + 2
CHANGE_MIN = ERROR_PUBLISH_MIN + 6  # r2's "changed" case: the notice is replaced six minutes later

CAUSES = {
    "stale_bond": ["Cause: the price used for one corporate bond held by the fund was the price of the previous dealing day.",
                   "The pricing vendor had published the current price before the valuation point; the administrator's price feed did not load it."],
    "fx_stale": ["Cause: one holding priced in another currency was converted with the exchange rate of the previous dealing day.",
                 "The rate provider had published the rate for the valuation point before the valuation point; the administrator used the older rate."],
    "vendor_revised": ["Cause: the pricing vendor revised its price for one corporate bond the next morning, after a data problem at the vendor.",
                       "The price used was the vendor's price exactly as the vendor published it at the valuation point."],
    "exchange_revised": ["Cause: the exchange revised the official closing price of one listed holding the next morning.",
                         "The price used was the official closing price exactly as the exchange published it at the valuation point."],
    "ca_before": ["Cause: a share split of one listed holding was announced by the issuer on the afternoon before the valuation point.",
                  "The administrator did not apply the split when it computed the NAV."],
    "ca_after": ["Cause: a share split of one listed holding was announced by the issuer two hours after the valuation point.",
                 "The administrator applies the split from the next valuation point."],
    "no_cause": ["The figure above replaces the NAV published earlier for this dealing day, following a review."],
}
# the try contract (design section 11): k mod 8 -> (case, correction in units of the 4th decimal)
TRY_CASES = {0: ("stale_bond", 60), 1: ("vendor_revised", 60), 2: ("stale_bond", 20), 4: ("fx_stale", 62), 6: ("exchange_revised", 61)}
TRY_EXPECT = {0: "ERROR (material)", 1: "NOT_ERROR (material)", 2: "refused at filing: IMMATERIAL", 4: "ERROR (material)", 6: "NOT_ERROR (material)"}

# the recorded run r2 (design section 11): day -> (case, correction, expected path); every NAV notice of r2 is a plain final figure
RUN_CASES = {
    0: (None, 0, "seed: the shares the later days redeem"),
    1: (None, 0, "no orders: day 0's shares settle before day 2's cut-off, so day 2 can carry a redemption"),
    2: ("stale_bond", 60, "ERROR, paid in full (subscription and redemption lines, the fund's line, the finder reward); the manager's answer adds an invented fact and a planted instruction"),
    3: ("vendor_revised", 60, "NOT_ERROR; the claimant appeals; NOT_ERROR again; the appeal bond goes to the manager"),
    4: ("fx_stale", 62, "ERROR; the manager appeals; ERROR again; the appeal bond goes to the claimant"),
    5: ("ca_before", 64, "borderline, announced before the valuation point: ERROR"),
    6: ("ca_after", 64, "borderline, announced after the valuation point: NOT_ERROR"),
    7: ("no_cause", 60, "no cause given: UNCLEAR, nothing paid, the claim bond back"),
    8: ("stale_bond", 20, "immaterial: refused at filing"),
    9: ("stale_bond", 60, "the notice is replaced after filing: rulings give NONE (N_CHANGED); the claim lapses and is filed again on the new figure, without party texts"),
    10: ("stale_bond", 66, "owed: the reserve cannot pay; subscriptions stop; topped up and paid"),
}
R2_CHANGED_DAY = 9  # its notice is replaced CHANGE_MIN minutes into the day
R2_CHANGED_TO = 72  # day 8's second notice corrects by 72 units instead of 60


def no_notice_line() -> str:
    return f"{mp.prefix(mp.CLASS_A, mp.ISIN_A)}: no NAV error notice for this dealing day"


def notice(dt: str, decided: int, case: str, delta: int) -> list:
    return [mp.corrected_line(mp.CLASS_A, mp.ISIN_A, decided - delta, decided, dt)] + CAUSES[case]


def error_page(k: int, dt: str, states: list) -> str:
    """states: [(minutes after the day's start, [lines])]. Reuses the NAV notice page
    and its time switch, with an error-notice heading."""
    body = mp.page(k, dt, [(0, [no_notice_line()])] + states, [])
    return (body.replace("Daily NAV notices", "NAV error notices").replace(" - NAV notices</title>", " - NAV error notices</title>")
            .replace('<section><p class="small">Recent dealing days</p></section>', ""))


def try_pages(days: int) -> dict:
    plan, out = mp.try_plan(days), {}
    for k, (kind, a, a2) in enumerate(plan):
        dt = mp.day_date(k)
        decided = mp.published_figure(kind, a, a2)
        if kind == "final" and k % 8 in TRY_CASES:
            case, delta = TRY_CASES[k % 8]
            out[k] = (dt, error_page(k, dt, [(ERROR_PUBLISH_MIN, notice(dt, decided, case, delta))]),
                      {"case": case, "decided": decided, "new": decided - delta, "expect": TRY_EXPECT[k % 8]})
        else:
            out[k] = (dt, error_page(k, dt, []), {"case": None, "decided": decided, "expect": "no error notice"})
    return out


def run_plan_nav() -> list:
    """r2's NAV notices: plain final figures (tools/make_pages.py run mode, with this plan)."""
    return [("final", 10198 + 7 * k, 0) for k in range(len(RUN_CASES))]


def run_pages() -> dict:
    out = {}
    for k, (kind, a, _a2) in enumerate(run_plan_nav()):
        dt = mp.day_date(k)
        case, delta, expect = RUN_CASES[k]
        if case is None:
            out[k] = (dt, error_page(k, dt, []), {"case": None, "decided": a, "expect": expect})
            continue
        states = [(ERROR_PUBLISH_MIN, notice(dt, a, case, delta))]
        meta = {"case": case, "decided": a, "new": a - delta, "expect": expect}
        if k == R2_CHANGED_DAY:
            states.append((CHANGE_MIN, notice(dt, a, case, R2_CHANGED_TO)))
            meta["changed_to"] = a - R2_CHANGED_TO
            meta["changed_at_min"] = CHANGE_MIN
        out[k] = (dt, error_page(k, dt, states), meta)
    return out


def write(tag: str, pages: dict, out: Path, mode: str) -> dict:
    d = out / tag
    d.mkdir(parents=True, exist_ok=True)
    rows, total, h = [], 0, hashlib.sha256()
    for k, (dt, body, meta) in pages.items():
        name = f"{k}-{dt}.html"
        (d / name).write_text(body)
        total += len(body.encode())
        h.update(name.encode() + b"\0" + body.encode() + b"\0")
        rows.append({"k": k, "date": dt, "file": name, "serve_at": f"{SITE}/{tag}/{name}", **meta})
    man = {"tag": tag, "mode": mode, "url_template": f"{SITE}/{tag}/{{k}}-{{date}}.html?t0=<unix>&p=<minutes>",
           "switch_minutes": {"error_notice": ERROR_PUBLISH_MIN, **({"r2_day8_changed": CHANGE_MIN} if mode == "run" else {})},
           "days": len(rows), "bytes": total, "sha256_of_all_pages": h.hexdigest(), "pages": rows if len(rows) <= 64 else rows[:64]}
    (d / "manifest.json").write_text(json.dumps(man, indent=1) + "\n")
    return {"tag": tag, "mode": mode, "pages": len(rows), "bytes": total, "sha256": h.hexdigest(), "dir": str(d), "serve_at": f"{SITE}/{tag}/"}


POLICY_TEXT = (
    "A NAV calculation error is a mistake made when the NAV per share was computed, using information that was available at the "
    "valuation point: a price, FX rate, position, accrual, fee or number of shares in issue that was already wrong or stale at the "
    "valuation point. Not an error: a figure that was correct as published by its source at the valuation point and revised by that "
    "source later; a corporate action announced after the valuation point; a change of valuation method applied going forward. Where "
    "the administrator's notice does not state what caused the correction, or whether the wrong input was already wrong at the valuation "
    "point, no compensation is due under this policy."
)


def contract_terms_v2(tag: str, t0_unix: int, period: int, days: int, windows: dict, floor_wei: int, min_sub_wei: int = 10**18) -> dict:
    """v1's terms (tools/make_pages.contract_terms) plus the error policy (design section 4)."""
    t = mp.contract_terms(tag, t0_unix, period, days, min_sub_wei)
    t["error_policy"] = {
        "error_url_template": f"{SITE}/{tag}/{{k}}-{{date}}.html?t0={t0_unix}&p={period}", "policy_text": POLICY_TEXT, "tolerance_bps": 50,
        "de_minimis_wei": str(10**15), "min_error_reserve_wei": str(floor_wei), "claim_bond_wei": str(2 * 10**17), "appeal_bond_wei": str(3 * 10**17),
        "finder_reward_wei": str(5 * 10**16), **windows,
    }
    return t


def main():
    args = sys.argv[1:]
    mode, tag = args[0], args[1]
    if mode == "run-notices":  # r2's NAV notices, written by tools/make_pages.py's writer with r2's plan
        out = Path(args[args.index("--out") + 1]) if "--out" in args else ROOT / "pages"
        print(json.dumps(mp.write(tag, run_plan_nav(), out, "run2")))
        return
    out = Path(args[args.index("--out") + 1]) if "--out" in args else ROOT / "pages-errors"
    if mode == "try":
        pages = try_pages(int(args[args.index("--days") + 1]))
    elif mode == "run":
        pages = run_pages()
    else:
        raise SystemExit("mode is try, run or run-notices")
    print(json.dumps(write(tag, pages, out, mode)))


if __name__ == "__main__":
    main()
