#!/usr/bin/env python3
"""Mutation check (pattern of coupon-cover/tools/mutate.py): break the
contract on purpose, one change at a time, and confirm that the direct-mode
tests catch every break.

    cd nd-contract && PYTHONPATH=. /home/claude/lcc-venv02/bin/python tools/mutate.py [numbers ...] [--jobs 2]

Each mutant is written to a temporary file and the tests are pointed at it
with ND_CONTRACT; the contract itself is never modified. The result is
written to examples/mutation-result.txt.
"""
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = "contracts/nav_desk.py"
TESTS = ["tests/direct/test_reading.py", "tests/direct/test_desk.py", "tests/direct/test_pages.py"]

MUTANTS = [
    # terms
    ("ISIN check digit ignored", "return _isin_check_digit(s[:11]) == s[11]", "return True"),
    ("QZ prefix not required", ' or not isin.startswith("QZ"):', ":"),
    ("t0 may be in the past", "if t0 < now + MIN_LEAD_SECONDS:", "if False:"),
    ("offsets may be equal", '1 <= o["publish"] < o["strike_close"] <= o["confirm_open"] < o["confirm_close"]', '1 <= o["publish"] <= o["strike_close"] <= o["confirm_open"] <= o["confirm_close"]'),
    ("one printed decimal allowed", "MIN_DECIMALS, MAX_DECIMALS = 2, 6", "MIN_DECIMALS, MAX_DECIMALS = 1, 6"),
    ("thousands separator equal to the decimal one", ' or f["thousands_separator"] == f["decimal_separator"]:', ":"),
    ("url placeholders not required", 'if tpl.count("{k}") != 1 or tpl.count("{date}") != 1:', "if False:"),
    ("placeholder in the host allowed", 'if "{" in authority:', "if False:"),
    ("private hosts allowed", "if _is_private_host(_host_of(tpl)):", "if False:"),
    ("currency label not checked", "if t[\"currency_label\"] != CURRENCY_LABEL:", "if False:"),
    ("unknown field allowed", "extra = sorted(k for k in t.keys() if k not in TERMS_KEYS)", "extra = []"),
    ("class name need not start with Class", 'if len(cw) < 2 or cw[0] != "class" or', "if len(cw) < 2 or"),
    # the calendar and the clock
    ("open day at t0 is day 0", "k = 0 if clock < t0 else (clock - t0) // p + 1", "k = 0 if clock <= t0 else (clock - t0) // p + 1"),
    ("orders after the last day", 'return k if k < t["days"] else None', "return k"),
    ("clock runs back", "now = max(int(self.clock), _to_micros(", "now = max(0, _to_micros("),
    ("strike a minute before publish", 'if now < c["publish"]:', 'if now < c["publish"] - 60:'),
    ("strike at the strike close", 'if now >= c["strike_close"]:\n            raise gl.vm.UserError(f"day {k}\'s strike window', 'if now > c["strike_close"]:\n            raise gl.vm.UserError(f"day {k}\'s strike window'),
    ("confirm a minute early", 'if now < c["confirm_open"]:', 'if now < c["confirm_open"] - 60:'),
    ("confirm at the window close", 'if now >= c["confirm_close"]:\n            raise', 'if now > c["confirm_close"]:\n            raise'),
    ("close an OPEN day early", 'if d["status"] == "OPEN" and now >= c["strike_close"]:', 'if d["status"] == "OPEN":'),
    ("close a STRUCK day early", 'elif d["status"] == "STRUCK" and now >= c["confirm_close"]:', 'elif d["status"] == "STRUCK":'),
    ("period in seconds lost", 's = _parse_minute(t["t0"]) + k * t["period_minutes"] * 60', 's = _parse_minute(t["t0"]) + k * t["period_minutes"]'),
    ("dealing date one day off", "(d0 + timedelta(days=k))", "(d0 + timedelta(days=k + 1))"),
    # orders
    ("refused subscription kept", '            self._credit(me, value)\n            return {"ok": False, "error": problem', '            return {"ok": False, "error": problem'),
    ("minimum subscription ignored", 'if not problem and value < int(t["min_subscription_wei"]):', "if False:"),
    ("two orders per investor per day", 'if f"{k}:{me}:{side}" in self.placed:', "if False:"),
    ("41 orders per day", 'if d is not None and d["orders"] >= MAX_ORDERS:', 'if d is not None and d["orders"] > MAX_ORDERS:'),
    ("minimum redemption ignored", 'if shares < t["min_redemption_micro"]:', "if False:"),
    ("redeem more than held", "if shares > have:", "if False:"),
    ("redeemed shares not locked", "self.free_shares[me] = u256(have - shares)", "self.free_shares[me] = u256(have)"),
    ("subscription cash not locked", "self.locked_subs = u256(int(self.locked_subs) + value)", "pass"),
    ("subscription not counted as paid in", "self.paid_in = u256(int(self.paid_in) + value)\n        try:\n            now = self._tick()", "try:\n            now = self._tick()"),
    # the pool
    ("anyone adds to the pool", "if me != self.manager or value <= 0:", "if value <= 0:"),
    ("reserve not added to the pool", "self.pool_wei = u256(int(self.pool_wei) + value)", "pass"),
    ("anyone releases", 'if gl.message.sender_address.as_hex.lower() != self.manager:\n            raise gl.vm.UserError("only the manager can release', 'if False:\n            raise gl.vm.UserError("only the manager can release'),
    ("release when disabled", 'if not t["release_allowed"]:', "if False:"),
    ("release below the floor", "if amount <= 0 or r - amount < floor:", "if amount <= 0:"),
    ("release with a day past its cut-off unsettled", 'if _cal(t, k)["cut_off"] <= now:', "if False:"),
    ("release not credited", "self._credit(self.manager, amount)", "pass"),
    # outcomes
    ("an estimate strikes", 'if r["kind"] in ("FINAL", "CORRECTED"):\n            d["status"] = "STRUCK"', 'if r["kind"] in ("FINAL", "CORRECTED", "ESTIMATED"):\n            d["status"] = "STRUCK"'),
    ("suspension at strike ignored", 'elif r["kind"] == "SUSPENDED":\n            self._decide(k, d, "SUSPENDED"', 'elif False:\n            self._decide(k, d, "SUSPENDED"'),
    ("a strike by correction not counted", '"corrections": 1 if r["kind"] == "CORRECTED" else 0', '"corrections": 0'),
    ("any FINAL seen as the same", 'if (kind == "FINAL" and r["nav"] == n1)', 'if (kind == "FINAL")'),
    ("correction of another figure applied", 'elif kind == "CORRECTED" and r["prev"] == n1 and st["corrections"] == 0:', 'elif kind == "CORRECTED" and st["corrections"] == 0:'),
    ("second correction applied", 'elif kind == "CORRECTED" and r["prev"] == n1 and st["corrections"] == 0:', 'elif kind == "CORRECTED" and r["prev"] == n1:'),
    ("suspension in the window ignored", 'elif kind == "SUSPENDED":\n            self._decide(k, d, "SUSPENDED", 0, now, "suspended', 'elif False:\n            self._decide(k, d, "SUSPENDED", 0, now, "suspended'),
    ("estimate in the window not contrary", 'elif kind in ("FINAL", "CORRECTED", "ESTIMATED"):', 'elif kind in ("FINAL", "CORRECTED"):'),
    ("no reading in the window is contrary", 'elif kind in ("FINAL", "CORRECTED", "ESTIMATED"):', 'elif kind in ("FINAL", "CORRECTED", "ESTIMATED", "NONE"):'),
    ("correction keeps the old price", 'self._decide(k, d, "FINAL", r["nav"], now, "corrected', 'self._decide(k, d, "FINAL", n1, now, "corrected'),
    ("close prices at a fixed figure", 'd["struck"]["n1"], now, "no decided contrary', '10000, now, "no decided contrary'),
    ("same corrected figure not seen", ' or (kind == "CORRECTED" and r["nav"] == n1):', ":"),
    ("a STRUCK day struck again", 'if d["status"] != "OPEN":', "if d[\"status\"] in DECIDED:"),
    ("a decided day confirmed again", 'if d["status"] != "STRUCK":\n            raise gl.vm.UserError(f"day {k} is {d[\'status\']}, not STRUCK")', 'if d["status"] == "OPEN":\n            raise gl.vm.UserError(f"day {k} is {d[\'status\']}, not STRUCK")'),
    ("attempts unbounded", 'if len(d["attempts"]) < MAX_ATTEMPTS_KEPT:', "if True:"),
    # settlement
    ("q for four decimals only", 'q = d["decided"]["nav"] * 10 ** (12 - t["number_format"]["decimals"])', 'q = d["decided"]["nav"] * 10 ** 8'),
    ("shares rounded up", "sh = a // q", "sh = -(-a // q)"),
    ("refund not credited", "self._credit(who, int(o[\"refund\"]))", "pass"),
    ("exactly funded counted unfunded", "funded = payout_total <= r + cost_total", "funded = payout_total < r + cost_total"),
    ("day's subscription cash not used for redemptions", "funded = payout_total <= r + cost_total", "funded = payout_total <= r"),
    ("unfunded redemptions paid", 'o["result"] = "FILLED" if funded else "RETURNED"', 'o["result"] = "FILLED"'),
    ("unfunded payouts taken from the pool", "new_pool = r + cost_total - (payout_total if funded else 0)", "new_pool = r + cost_total - payout_total"),
    ("redeemed shares not burned", "self.total_shares = u256(int(self.total_shares) - s)", "pass"),
    ("returned shares not freed", "self.free_shares[who] = u256(int(self.free_shares.get(who) or 0) + s)", "pass"),
    ("subscription cash left locked", "self.locked_subs = u256(int(self.locked_subs) - sub_total)", "pass"),
    ("refunded day credits nothing", 'o["result"], o["refund"] = "REFUNDED", o["amount"]', 'o["result"], o["refund"] = "REFUNDED", "0"'),
    ("refunded day moves the pool", "new_pool = r\n            summary", "new_pool = r + sub_total\n            summary"),
    ("A below q marked filled", 'o["result"] = "FILLED" if sh > 0 else "REFUNDED"', 'o["result"] = "FILLED"'),
    ("settle an undecided day", 'if d["status"] not in DECIDED:', "if False:"),
    ("settle without the strike's mark", 'if not d["marks"]["decision"] or (d["struck"] is not None and not d["marks"]["strike"]):', 'if not d["marks"]["decision"]:'),
    ("settle without any mark", 'if not d["marks"]["decision"] or (d["struck"] is not None and not d["marks"]["strike"]):', "if False:"),
    ("a day settled twice", "self.next_settle = u256(i + 1)", "self.next_settle = u256(i)"),
    # finality
    ("anyone marks finality", 'if gl.message.sender_address != gl.message.contract_address:\n            raise gl.vm.UserError("only this contract can mark', 'if False:\n            raise gl.vm.UserError("only this contract can mark'),
    ("strike mark ignores the hash", ' and h == _strike_hash(k, d) and not d["marks"]["strike"]:', ' and not d["marks"]["strike"]:'),
    ("decision mark ignores the hash", ' and h == _decision_hash(k, d) and not d["marks"]["decision"]:', ' and not d["marks"]["decision"]:'),
    ("remark re-posts a strike mark already there", 'if d["struck"] is not None and not d["marks"]["strike"]:', 'if d["struck"] is not None:'),
    ("decision mark not posted", '        self._post(k, "decision", _decision_hash(k, d))\n\n    def _log', '        pass\n\n    def _log'),
    ("strike mark not posted", 'self._post(k, "strike", _strike_hash(k, d))\n            out.update(status="STRUCK"', 'pass\n            out.update(status="STRUCK"'),
    # withdraw
    ("withdraw above the credit", "if not 0 < amount <= have:", "if not 0 < amount:"),
    ("withdraw does not debit", "self.claims[k] = u256(have - amount)", "self.claims[k] = u256(have)"),
    ("withdrawal not counted", "self.withdrawn = u256(int(self.withdrawn) + amount)", "pass"),
    # R0, R1
    ("administrator's name not checked", "if f\" {adm} \" not in f\" {_name_words(' '.join(lines[:ANCHOR_LINES]))} \":", "if False:"),
    ("administrator's name anywhere", "_name_words(' '.join(lines[:ANCHOR_LINES]))", "_name_words(' '.join(lines))"),
    ("long page cut instead of refused", 'if len(text) > PAGE_CHARS:\n        return "", True', 'if False:\n        return "", True'),
    ("delimiters left in the page", 'text = text.replace(PAGE_BEGIN, " ").replace(PAGE_END, " ").replace("=====", " ")', "text = text"),
    ("too many ISIN lines allowed", 'if len(L) > MAX_ISIN_LINES:\n        return _no("N_TOO_MANY")', 'if False:\n        return _no("N_TOO_MANY")'),
    ("copy not compared", "if sorted(_norm(c) for c in copied) != sorted(L):", "if False:"),
    ("copy compared as a set", "if sorted(_norm(c) for c in copied) != sorted(L):", "if set(_norm(c) for c in copied) != set(L):"),
    ("copy may be a subset", "if sorted(_norm(c) for c in copied) != sorted(L):", "if not set(_norm(c) for c in copied) <= set(L):"),
    ("second ISIN on a line allowed", "if any(len(_isins(ln)) > 1 for ln in L):", "if False:"),
    # R2, R3
    ("later date not seen", "if any(iso is not None and iso > date for ln in L", "if any(False for ln in L"),
    ("two NAV lines for the day", 'if len(Ld) > 1:\n        return _no("N_MIXED")', 'if False:\n        return _no("N_MIXED")'),
    ("second date on the line allowed", "if len(spans) > 1:", "if len(spans) > 2:"),
    ("ambiguous numeric dates not counted", "if w == 1 and _numeric_date_like(text):\n                hit = (a, b, None, w)", "if False:\n                hit = (a, b, None, w)"),
    ("ambiguous numeric date guessed", "            else:\n                return None\n    elif len(parts) == 3:", "            else:\n                d, m = a, b\n    elif len(parts) == 3:"),
    ("whole-token dates off", "if _boundary_before(s, i) and _boundary_after(s, i + len(tok)):", "if True:"),
    ("weekday not checked", "if weekday >= 0 and day.weekday() != weekday:", "if False:"),
    # R4
    ("negation off", 'if "NEG" in found:', "if False:"),
    ("estimate off", 'if "EST" in found:', "if False:"),
    ("conditional off", 'if "COND" in found:', "if False:"),
    ("pricing and income words off", 'if "STATUS" in found:', "if False:"),
    ("'no' before a digit a negation", ' and not (x == "no" and nxt[:1] in DIGITS and nxt != "")', ""),
    ("'may' next to a digit a condition", 'if x == "may" and ((prv', 'if False and ((prv'),
    ("'until further notice' never exempt", 'elif x == "until" and w[k + 1:k + 3] == ["further", "notice"] and untils < exempt:', "elif False:"),
    ("'until further notice' exempt anywhere", " and untils < exempt:", ":"),
    ("expect* and intend* off", "if any(x.startswith(p) for p in CONDITIONAL_PREFIXES):", "if False:"),
    ("'subject to' and 'to be' off", "if pair in CONDITIONAL_PHRASES:", "if False:"),
    ("'under review' and 'i-nav' off", "if pair in ESTIMATE_PHRASES:", "if False:"),
    ("refusal words on the NAV line only", "for x in D:\n        found |=", "for x in [ln]:\n        found |="),
    ("contractions not read", '.replace("n\'t", " not")\n    return "".join', '\n    return "".join'),
    ("'est' not an estimate", '"estimation", "est", "indicative"', '"estimation", "indicative"'),
    ("'swing' not refused", 'ADJUSTMENT_WORDS = ("swing", "swung",', 'ADJUSTMENT_WORDS = ("swung",'),
    ("'ex' not refused", 'INCOME_WORDS = ("ex", "xd",', 'INCOME_WORDS = ("xd",'),
    # R5, R6
    ("footnote marks from the HTML off", "if marks and any(tok in marks for tok in ln.split(\" \")):", "if False:"),
    ("superscripts allowed", "if any(c in ln for c in SUPERSCRIPTS):", "if False:"),
    ("*, daggers touching a digit allowed", "if c in FOOT_MARKS and", "if False and"),
    ("decimals not exact", "(places > 0 and (not sep or len(frac) != places))", "(places > 0 and not sep)"),
    ("zero NAV allowed", "if v is None or v <= 0 or v > MAX_NAV:", "if v is None or v > MAX_NAV:"),
    ("minus allowed", 'if a > 0 and s_nodate[a - 1] == "-" or a > 1 and s_nodate[a - 2:a] == "- ":', "if False:"),
    ("label not required", "if after < 0 and not before and not _prev_form(s_nodate, a, b):", "if False:"),
    ("letter glued before a number", "if a > 0 and s_nodate[a - 1].isalpha() and not before:", "if False:"),
    ("letter glued after a number", "if b < len(s_nodate) and s_nodate[b].isalpha() and after < 0:", "if False:"),
    ("other currency allowed", "if any(_has_token(rest, m) for m in CURRENCY_CODES) or any(m in rest for m in CURRENCY_SYMBOLS):", "if False:"),
    ("thousands grouping not enforced", "if len(groups) == 1 and thou and len(whole) > 3:", "if False:"),
    ("leading zero allowed", 'if len(whole) > 1 and whole[0] == "0" and len(groups) == 1:', "if False:"),
    # R7, R8
    ("'(previously' not required", '_seq(toks, f + 1, ("(", "previously")) == f + 3 and ', '_seq(toks, f + 1, ("(",)) == f + 2 and '),
    ("correction to the same figure allowed", "if prev == nav:", "if False:"),
    ("every '. ' cuts", 'cut = ln[k:i].strip(".") not in ABBREVIATIONS', "cut = True"),
    ("'!' does not cut", 'cut = ch in ";?!"', 'cut = ch in ";?"'),
    ("'is' not filler", '(":",), ("=",), ("is",))', '(":",), ("=",))'),
    # decisions after phase 1: the date inside the template, R4b
    ("'on <date>' not accepted", 'toks[q - 1]["t"] in ("for", "on")', 'toks[q - 1]["t"] in ("for",)'),
    ("R4b off", 'if any(w.startswith(STATUS_PREFIXES) for w in ws) or (kind != "SUSPENDED" and any(w.startswith(SUSPEND_PREFIX) for w in ws)):', "if False:"),
    ("R4b ignores suspensions", ' or (kind != "SUSPENDED" and any(w.startswith(SUSPEND_PREFIX) for w in ws)):', ":"),
    ("R4b refuses a suspension beside a suspension", '(kind != "SUSPENDED" and any(w.startswith(SUSPEND_PREFIX) for w in ws))', "any(w.startswith(SUSPEND_PREFIX) for w in ws)"),
    ("R4b also on the NAV line", "        if x == ln:\n            continue\n        ws = _words(x)", "        ws = _words(x)"),
    ("R4b without 'amend'", 'STATUS_PREFIXES = ("correct", "restat", "amend")', 'STATUS_PREFIXES = ("correct", "restat")'),
    ("R4b without 'restat'", 'STATUS_PREFIXES = ("correct", "restat", "amend")', 'STATUS_PREFIXES = ("correct", "amend")'),
    ("R4b 'suspend' misses 'suspension'", 'SUSPEND_PREFIX = "suspen"', 'SUSPEND_PREFIX = "suspend"'),
    # code review 1: the closed NAV line, the withdrawal family, the pool's release
    ("closed NAV line off", 'if any(q < first or q >= end for q, tk in enumerate(toks) if tk["t"] not in allowed and tk["t"] not in CLOSED_LINE_MARKS):', "if False:"),
    ("closed line checked before the template only", "if any(q < first or q >= end for q, tk", "if any(q < first for q, tk"),
    ("class words not allowed outside the template", 'allowed = set(_name_words(t["fund_name"]).split()) | set(cls) | set(CLOSED_LINE_WORDS)', 'allowed = set(_name_words(t["fund_name"]).split()) | set(CLOSED_LINE_WORDS)'),
    ("any mark allowed outside the template", 'CLOSED_LINE_MARKS = ("(", ")", ":", "-", "|")', 'CLOSED_LINE_MARKS = ("(", ")", ":", "-", "|", "<p>")'),
    ("withdrawal prefixes off", "if x.startswith(WITHDRAWAL_PREFIXES):", "if False:"),
    ("withdrawal words off", " or x in WITHDRAWAL_WORDS:", ":"),
    ("'lift*' not refused", '"replac", "lift", "resum"', '"replac", "resum"'),
    ("'(previously' never exempt", 'if x == "previously" and prevs < exempt_prev:', "if False:"),
    ("'previously' exempt anywhere", " and prevs < exempt_prev:", ":"),
    ("a second line for the class allowed", "if f\" {' '.join(cls)} \" in f\" {' '.join(ws)} \":", "if False:"),
    ("'unaudited' not filler", '("(", "unaudited", ")"), ("unaudited",),', ""),
    ("no wind-down release", 'wound_down = int(self.next_settle) == int(self.day_count) and now >= _cal(t, t["days"] - 1)["confirm_close"]', "wound_down = False"),
    ("wind-down before the last window closes", ' and now >= _cal(t, t["days"] - 1)["confirm_close"]', ""),
    ("wind-down with a day unsettled", "wound_down = int(self.next_settle) == int(self.day_count) and now", "wound_down = now"),
    ("release beside redemptions on the open day", 'if ko is not None and str(ko) in self.days and json.loads(self.days[str(ko)])["reds"] > 0:', "if False:"),
    # consensus
    ("validator ignores the NAV", 'return all(a[x] == b[x] for x in ("kind", "reason", "nav", "prev", "date"))', 'return all(a[x] == b[x] for x in ("kind", "reason", "date"))'),
    ("validator tolerates one unit", 'return all(a[x] == b[x] for x in ("kind", "reason", "nav", "prev", "date"))',
     'return a["kind"] == b["kind"] and abs(a["nav"] - b["nav"]) <= 1 and all(a[x] == b[x] for x in ("reason", "prev", "date"))'),
    ("leader's date not checked", 'if r.get("reason") != "" or r.get("date") != date:', 'if r.get("reason") != "":'),
    ("leader's correction not checked", 'if k == "CORRECTED" and not (0 < nav <= MAX_NAV and 0 < prev <= MAX_NAV and nav != prev):', "if False:"),
]

# Equivalent mutants, left out because no test can tell them apart from the contract (each rule is also enforced elsewhere):
# - "digits in other clauses allowed" (R8): every digit on the NAV line outside the ISIN is a number counted by the
#   template check or the dealing date, which must stand inside the template; R8's digit rule stays as a second guard.
# - "any word before the date will do": a <date> token can enter a template only through the 'for/on <date>' filler.
# - since the closed NAV line (code review 1), which runs last and refuses with the same reason (N_STATUS), four earlier
#   checks are a second guard only: "two templates allowed" (the second template's words lie outside the first),
#   "extra numbers allowed" (a number outside the template is not an allowed word), "class words in other clauses
#   allowed" (another clause's other words refuse the line) and "date need not be inside the template" (a date outside
#   the template is not an allowed word). Each is kept in the contract; each case is still tested.


def run(i, label, src, old, new, tmp, env):
    path = tmp / f"mutant_{i:03d}.py"
    path.write_text(src.replace(old, new))
    r = subprocess.run([sys.executable, "-m", "pytest", *TESTS, "-q", "-x", "-p", "no:cacheprovider"],
                       cwd=ROOT, env={**env, "ND_CONTRACT": str(path)}, capture_output=True, text=True)
    return i, label, r.returncode != 0


def main() -> int:
    args = sys.argv[1:]
    jobs = int(args[args.index("--jobs") + 1]) if "--jobs" in args else 2
    only = [a for a in args if a.isdigit() and (args.index(a) == 0 or args[args.index(a) - 1] != "--jobs")]
    src = (ROOT / SRC).read_text()
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    tmp = Path(tempfile.mkdtemp(prefix="nd-mutants-"))
    todo = []
    for i, (label, old, new) in enumerate(MUTANTS, 1):
        if only and str(i) not in only:
            continue
        n = src.count(old)
        if n != 1:
            print(f"SETUP ERROR  {i} {label}: pattern found {n} times")
            return 2
        todo.append((i, label, old, new))
    lines = []
    with ThreadPoolExecutor(max_workers=jobs) as ex:
        futs = [ex.submit(run, i, label, src, old, new, tmp, env) for i, label, old, new in todo]
        for f in futs:
            i, label, ok = f.result()
            line = f"{'caught ' if ok else 'MISSED '} {i:3d} {label}"
            print(line, flush=True)
            lines.append((ok, line))
    caught = sum(1 for ok, _l in lines if ok)
    missed = [l for ok, l in lines if not ok]
    summary = f"{caught} of {len(lines)} mutants caught" + (": missed " + "; ".join(m.split(None, 2)[2] for m in missed) if missed else "")
    print(summary)
    if not only:
        (ROOT / "examples" / "mutation-result.txt").write_text("\n".join(l for _o, l in lines) + "\n" + summary + "\n")
    return 0 if caught == len(lines) else 1


if __name__ == "__main__":
    sys.exit(main())
