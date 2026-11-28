#!/usr/bin/env python3
"""Write NAV Desk's fictional NAV notice pages (pattern of
coupon-cover/tools/make_pages.py and dividend-declared's switch script).

    python3 tools/make_pages.py run <tag> [--out pages]            (a) the recorded live run: days 0-4
    python3 tools/make_pages.py try <tag> --days K [--out pages]   (b) the try contract: every day k = 0 ... K-1

Pages go to <out>/<tag>/<k>-<date>.html and are meant to be served at
  https://nav-desk.brilliantnodes.com/notices/<tag>/<k>-<date>.html
The contract's URL template is then
  https://nav-desk.brilliantnodes.com/notices/<tag>/{k}-{date}.html?t0=<unix>&p=<period minutes>
(tools/live.py and tools/deploy_try.py write it). The page reads t0 and p from
its own address, works out day k's start s = t0 + k * p * 60 and shows the
notice of the right moment: before s + 2 min the NAV is "not yet published";
from s + 2 min (the publish time) the day's notice; special days switch once
more (an estimate becomes the final figure at s + 5 min, inside the strike
window; a final figure is corrected at s + 10 min, inside the correction
window). The later notices are base64 inside the script, so the static HTML
shows only the "not yet published" line. Stated limit: the page source holds
the day's future test NAV.

Special days of the try pages (design section 10): k mod 8 = 3 estimated then
final, 5 corrected, 7 suspended; every other day a final NAV. The NAV path is
deterministic (sha256 of the day number) with moves of at most 0.0020.

Everything is fictional: Harbourline Global Balanced Fund (Class A Acc, ISIN
QZHRBLGB0A10; Class B Acc, QZHRBLGB0B19), administrator Corvane Fund
Administration Ltd. 1 test GEN stands for 1 unit of the fund's currency.
"""
import base64
import hashlib
import html
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://nav-desk.brilliantnodes.com/notices"
FUND = "Harbourline Global Balanced Fund"
CLASS_A, ISIN_A = "Class A Acc", "QZHRBLGB0A10"
CLASS_B, ISIN_B = "Class B Acc", "QZHRBLGB0B19"
ADMIN = "Corvane Fund Administration Ltd"
D0 = "2026-12-07"
DECIMALS = 4
PUBLISH_MIN, EST_FINAL_MIN, CORRECT_MIN = 2, 5, 10  # minutes after the day's start
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")

STYLE = ("body{font-family:Georgia,'Times New Roman',serif;max-width:760px;margin:40px auto;padding:0 20px;color:#1d2330;background:#fbfaf7;line-height:1.55}"
         "header{border-bottom:2px solid #1d2330;margin-bottom:20px}h1{font-size:26px;margin:0}h2{font-size:17px;font-weight:normal;margin:6px 0 12px}"
         "section{border-top:1px solid #d8d4ca;padding:8px 0}p{margin:6px 0}.small{font-size:13px;color:#666}"
         "footer{margin-top:36px;padding-top:10px;border-top:1px solid #d8d4ca;color:#777;font-size:13px}")
FOOT = "Fictional fund and administrator, published for a GenLayer NAV Desk demonstration by Brilliant Nodes. Test figures only; no investment information."


def day_date(k: int, d0: str = D0) -> str:
    return (date.fromisoformat(d0) + timedelta(days=k)).isoformat()


def long_date(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def nav_text(n: int) -> str:
    s = str(n).rjust(DECIMALS + 1, "0")
    return s[:-DECIMALS] + "." + s[-DECIMALS:]


def prefix(cls: str, isin: str) -> str:
    return f"{FUND} {cls} (ISIN {isin})"


def final_line(cls, isin, n, dt):
    return f"{prefix(cls, isin)}: final NAV per share for {long_date(dt)}: {nav_text(n)} test GEN"


def estimated_line(cls, isin, n, dt):
    return f"{prefix(cls, isin)}: estimated NAV per share for {long_date(dt)}: {nav_text(n)} test GEN"


def corrected_line(cls, isin, new, prev, dt):
    return f"{prefix(cls, isin)}: corrected NAV per share for {long_date(dt)}: {nav_text(new)} test GEN (previously {nav_text(prev)} test GEN)"


def suspended_line(cls, isin, dt):
    return f"{prefix(cls, isin)}: dealing in {cls} is suspended for {long_date(dt)} until further notice"


def pending_line(cls, isin):
    return f"{prefix(cls, isin)}: the NAV per share for this dealing day is published after the valuation point"


def block(lines) -> str:
    return "\n".join(f"<p>{html.escape(x)}</p>" for x in lines)


def b64(s: str) -> str:
    return base64.b64encode(s.encode()).decode()


def page(k: int, dt: str, states: list, history: list) -> str:
    """states: [(minutes after the day's start, [lines])], shown from that minute on."""
    hist = "".join(f"<p class=\"small\">{html.escape(h)}</p>" for h in history)
    notice = {"k": k, "states": [{"from": m, "html": b64(block(lines))} for m, lines in states]}
    script = f"""<script>
(function () {{
  var NOTICE = {json.dumps(notice)};
  var q = new URLSearchParams(location.search), t0 = Number(q.get("t0")), p = Number(q.get("p"));
  if (!t0 || !p) return;
  var s = t0 + NOTICE.k * p * 60, now = Date.now() / 1000, pick = null;
  for (var i = 0; i < NOTICE.states.length; i++) if (now >= s + NOTICE.states[i].from * 60) pick = NOTICE.states[i];
  if (pick) document.getElementById("notice").innerHTML = decodeURIComponent(escape(atob(pick.html)));
}})();
</script>"""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(ADMIN)} - NAV notices</title>
<meta name="robots" content="noindex">
<style>{STYLE}</style>
</head>
<body>
<header><h1>{html.escape(ADMIN)}</h1><h2>Daily NAV notices - {html.escape(FUND)}</h2></header>
<section id="notice">
{block([pending_line(CLASS_A, ISIN_A), pending_line(CLASS_B, ISIN_B)])}
</section>
<section><p class="small">Recent dealing days</p>{hist}</section>
<footer>{html.escape(FOOT)}</footer>
{script}
</body>
</html>
"""


def class_b(n: int) -> int:
    return max(1, n - 345)


def day_states(kind: str, dt: str, a: int, a2: int = 0) -> list:
    """The notice states for one day of kind final, est_final (a = estimate, a2 = final), corrected (a = first, a2 = corrected), suspended."""
    if kind == "final":
        return [(PUBLISH_MIN, [final_line(CLASS_A, ISIN_A, a, dt), final_line(CLASS_B, ISIN_B, class_b(a), dt)])]
    if kind == "est_final":
        return [(PUBLISH_MIN, [estimated_line(CLASS_A, ISIN_A, a, dt), estimated_line(CLASS_B, ISIN_B, class_b(a), dt)]),
                (EST_FINAL_MIN, [final_line(CLASS_A, ISIN_A, a2, dt), final_line(CLASS_B, ISIN_B, class_b(a2), dt)])]
    if kind == "corrected":
        return [(PUBLISH_MIN, [final_line(CLASS_A, ISIN_A, a, dt), final_line(CLASS_B, ISIN_B, class_b(a), dt)]),
                (CORRECT_MIN, [corrected_line(CLASS_A, ISIN_A, a2, a, dt), final_line(CLASS_B, ISIN_B, class_b(a), dt)])]
    if kind == "suspended":
        return [(PUBLISH_MIN, [suspended_line(CLASS_A, ISIN_A, dt), suspended_line(CLASS_B, ISIN_B, dt)])]
    raise ValueError(kind)


def history_rows(published: list, k: int) -> list:
    """The last three dealing days before k, without the ISIN (rows of a table)."""
    out = []
    for j in range(max(0, k - 3), k):
        dt, fig = published[j]
        out.append(f"{long_date(dt)} | {CLASS_A} | " + ("dealing suspended" if fig is None else f"{nav_text(fig)} test GEN"))
    return list(reversed(out))


# ------------------------------------------------------------------ the plans

RUN_PLAN = [  # (kind, a, a2): the recorded live run of section 11
    ("final", 10198, 0),  # day 0: Bob's (and Carol's) shares, for the netting day
    ("corrected", 10210, 10215),  # day 1: corrected in the window, re-priced
    ("final", 10234, 0),  # day 2: the netting day of the worked example (N = 1.0234)
    ("suspended", 0, 0),  # day 3: suspended, refunded
    ("est_final", 10236, 10241),  # day 4: estimated, then final inside the strike window
]
RUN_CASE = {0: "seed", 1: "corrected", 2: "netting", 3: "suspended", 4: "estimated-then-final"}


def try_kind(k: int) -> str:
    return {3: "est_final", 5: "corrected", 7: "suspended"}.get(k % 8, "final")


def try_plan(days: int) -> list:
    out, n = [], 10000
    for k in range(days):
        h = int(hashlib.sha256(f"nav-desk-try-{k}".encode()).hexdigest(), 16)
        n = max(5000, n + h % 41 - 20)
        kind = try_kind(k)
        if kind == "est_final":
            est = n + (h >> 8) % 7 + 1  # an estimate a little off the final figure
            out.append((kind, est, n))
        elif kind == "corrected":
            c = (h >> 8) % 9 + 1
            new = n + c if (h >> 16) % 2 else n - c
            out.append((kind, n, new))
            n = new
        elif kind == "suspended":
            out.append((kind, 0, 0))
        else:
            out.append((kind, n, 0))
    return out


def published_figure(kind, a, a2):
    return {"final": a, "est_final": a2, "corrected": a2, "suspended": None}[kind]


def build(plan: list, d0: str = D0) -> dict:
    pages, published = {}, []
    for k, (kind, a, a2) in enumerate(plan):
        dt = day_date(k, d0)
        pages[k] = (dt, page(k, dt, day_states(kind, dt, a, a2), history_rows(published, k)))
        published.append((dt, published_figure(kind, a, a2)))
    return pages


def expect_of(kind, a, a2) -> dict:
    if kind == "final":
        return {"strike": f"FINAL {a}", "confirm": "seen", "close": f"FINAL {a}"}
    if kind == "est_final":
        return {"strike_before_+5min": "ESTIMATED (nothing)", "strike_from_+5min": f"FINAL {a2}", "close": f"FINAL {a2}"}
    if kind == "corrected":
        return {"strike": f"FINAL {a}", "confirm_before_+10min": "seen", "confirm_from_+10min": f"CORRECTED {a2} (previously {a}): FINAL {a2}"}
    return {"strike": "SUSPENDED: every order refunded"}


def contract_terms(tag: str, t0_unix: int, period: int, days: int, min_sub_wei: int = 10**18) -> dict:
    """The terms tools/live.py and tools/deploy_try.py deploy with (tested in tests/direct/test_pages.py)."""
    from datetime import datetime, timezone
    return {
        "fund_name": FUND, "class_name": CLASS_A, "isin": ISIN_A, "administrator": ADMIN,
        "url_template": f"{SITE}/{tag}/{{k}}-{{date}}.html?t0={t0_unix}&p={period}",
        "number_format": {"decimal_separator": ".", "thousands_separator": "", "decimals": DECIMALS}, "currency_label": "test GEN",
        "dealing_date_0": D0, "t0": datetime.fromtimestamp(t0_unix, timezone.utc).strftime("%Y-%m-%d %H:%M"), "period_minutes": period,
        "offsets_minutes": {"publish": PUBLISH_MIN, "strike_close": 8, "confirm_open": 8, "confirm_close": 14}, "days": days,
        "min_subscription_wei": str(min_sub_wei), "min_redemption_micro": 100000, "pool_floor_wei": "0", "release_allowed": False,
    }


def write(tag: str, plan: list, out: Path, mode: str) -> dict:
    d = out / tag
    d.mkdir(parents=True, exist_ok=True)
    rows, total, h = [], 0, hashlib.sha256()
    for k, (dt, body) in build(plan).items():
        name = f"{k}-{dt}.html"
        (d / name).write_text(body)
        total += len(body.encode())
        h.update(name.encode() + b"\0" + body.encode() + b"\0")
        kind, a, a2 = plan[k]
        rows.append({"k": k, "date": dt, "kind": kind, "file": name, "serve_at": f"{SITE}/{tag}/{name}", "expect": expect_of(kind, a, a2),
                     **({"case": RUN_CASE.get(k, "")} if mode == "run" else {})})
    man = {"tag": tag, "mode": mode, "dealing_date_0": D0, "decimals": DECIMALS, "url_template": f"{SITE}/{tag}/{{k}}-{{date}}.html?t0=<unix>&p=<minutes>",
           "switch_minutes": {"publish": PUBLISH_MIN, "estimate_to_final": EST_FINAL_MIN, "correction": CORRECT_MIN}, "days": len(plan),
           "bytes": total, "sha256_of_all_pages": h.hexdigest(), "pages": rows if mode == "run" or len(rows) <= 64 else rows[:64], "pages_listed": min(len(rows), 64) if mode == "try" else len(rows)}
    (d / "manifest.json").write_text(json.dumps(man, indent=1) + "\n")
    return {"tag": tag, "mode": mode, "pages": len(rows), "bytes": total, "sha256": h.hexdigest(), "dir": str(d), "serve_at": f"{SITE}/{tag}/"}


def main():
    args = sys.argv[1:]
    mode, tag = args[0], args[1]
    out = Path(args[args.index("--out") + 1]) if "--out" in args else ROOT / "pages"
    if mode == "run":
        plan = RUN_PLAN
    elif mode == "try":
        plan = try_plan(int(args[args.index("--days") + 1]))
    else:
        raise SystemExit("mode is run or try")
    print(json.dumps(write(tag, plan, out, mode)))


if __name__ == "__main__":
    main()
