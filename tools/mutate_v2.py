#!/usr/bin/env python3
"""Mutation check for NAV Desk v2's error-claim code (pattern of tools/mutate.py):
break contracts/nav_desk_v2.py on purpose, one change at a time, and confirm that
tests/direct/test_claims.py catches every break. v1's code is covered by
tools/mutate.py and is unchanged in v2 (all 323 v1 tests pass on v2).

    PYTHONPATH=. /home/claude/lcc-venv02/bin/python tools/mutate_v2.py [numbers ...] [--jobs 4]

Each mutant is written to a temporary file and the tests are pointed at it with
ND_CONTRACT_V2; the contract itself is never modified. The result is written to
examples/mutation-result-v2.txt.
"""
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = "contracts/nav_desk_v2.py"
TESTS = ["tests/direct/test_claims.py"]

MUTANTS = [
    # terms: the error policy
    ("policy keys not checked", "if not isinstance(p, dict) or sorted(p.keys()) != sorted(POLICY_KEYS):", "if not isinstance(p, dict):"),
    ("error template may equal the notice template", 'if tpl == out["url_template"]:', "if False:"),
    ("error template on another host", 'if _host_of(tpl) != _host_of(out["url_template"]):', "if False:"),
    ("policy text length not checked", "if not MIN_POLICY_CHARS <= len(txt) <= MAX_POLICY_CHARS:", "if False:"),
    ("runs of '=' allowed in the policy", ' or "===" in txt or', " or"),
    ("tolerance 0 allowed", 'bps = _int_in(p["tolerance_bps"], 1, MAX_TOLERANCE_BPS)', 'bps = _int_in(p["tolerance_bps"], 0, MAX_TOLERANCE_BPS)'),
    ("odd appeal window allowed", 'if pol["appeal_window"] % 2:', "if False:"),
    ("zero claim bond allowed", '(("claim_bond_wei", 1), ', '(("claim_bond_wei", 0), '),
    ("reward above the claim bond", 'if int(pol["finder_reward_wei"]) > int(pol["claim_bond_wei"]):', "if False:"),
    ("floor below the reward", 'if v is None or not int(pol["finder_reward_wei"]) <= v <= MAX_WEI:', "if v is None or not 0 <= v <= MAX_WEI:"),
    # subscribe and release
    ("owed claims do not stop subscriptions", 'if int(self.owed_head) < int(self.owed_tail):\n                    problem = "subscriptions are closed',
     'if False:\n                    problem = "subscriptions are closed'),
    ("reserve floor does not gate subscriptions", 'elif int(self.error_reserve_wei) < int(t["error_policy"]["min_error_reserve_wei"]):', "elif False:"),
    ("release beside a live claim", 'if int(self.live_claims) > 0 or int(self.owed_head) < int(self.owed_tail) or (int(self.pool_due_wei) > 0 and _open_day(t, now) is not None):',
     "if False:"),
    ("the fund's line does not lock release while dealing", "or (int(self.pool_due_wei) > 0 and _open_day(t, now) is not None):", ":"),
    ("the fund's line locks release after the last cut-off", "or (int(self.pool_due_wei) > 0 and _open_day(t, now) is not None):", "or int(self.pool_due_wei) > 0:"),
    # settlement
    ("settled_at not recorded", 'd["settled_at"] = now', 'd["settled_at"] = 0'),
    ("claim horizon not recorded", 'self.claimable_until = u256(max(int(self.claimable_until), now + pol["claim_window"] * 60))', "pass"),
    ("claim horizon for days without a fill", 'if pol is not None and d["status"] == "FINAL" and d["filled"]:', 'if pol is not None and d["status"] == "FINAL":'),
    # the reserve
    ("anyone posts to the reserve", "if me != self.manager or value <= 0 or pol is None:", "if value <= 0 or pol is None:"),
    ("deposit not credited", 'self._credit(me, value)\n        return {"ok": value > 0', 'return {"ok": value > 0'),
    ("anyone withdraws the reserve", 'if gl.message.sender_address.as_hex.lower() != self.manager:\n            raise gl.vm.UserError("only the manager can withdraw the error reserve")',
     'if False:\n            raise gl.vm.UserError("only the manager can withdraw the error reserve")'),
    ("reserve withdrawn beside a live claim", 'if int(self.live_claims) > 0:\n            raise gl.vm.UserError("an error claim is open', 'if False:\n            raise gl.vm.UserError("an error claim is open'),
    ("reserve withdrawn while owed", 'if int(self.owed_head) < int(self.owed_tail) or int(self.pool_due_wei) > 0:\n            raise gl.vm.UserError("error compensation is owed',
     'if False:\n            raise gl.vm.UserError("error compensation is owed'),
    ("reserve withdrawn while the fund's line is owed", 'if int(self.owed_head) < int(self.owed_tail) or int(self.pool_due_wei) > 0:\n            raise gl.vm.UserError("error compensation is owed',
     'if int(self.owed_head) < int(self.owed_tail):\n            raise gl.vm.UserError("error compensation is owed'),
    ("reserve withdrawn beside an unsettled day", 'if int(self.next_settle) < int(self.day_count):\n            raise gl.vm.UserError("a day with orders',
     'if False:\n            raise gl.vm.UserError("a day with orders'),
    ("reserve withdrawn inside a claim window", "if now < int(self.claimable_until):", "if False:"),
    ("reserve below the floor while dealing", 'most = r - int(pol["min_error_reserve_wei"]) if dealing else r', "most = r"),
    ("reserve withdrawal not credited", 'self._credit(self.manager, amount)\n        return {"ok": True, "withdrawn_to_credit"', 'return {"ok": True, "withdrawn_to_credit"'),
    # filing
    ("the manager may file", 'if me == self.manager:\n            raise gl.vm.UserError("the manager cannot file', 'if False:\n            raise gl.vm.UserError("the manager cannot file'),
    ("a day not settled at a NAV may be claimed", 'if d["status"] != "FINAL":\n            raise gl.vm.UserError(f"day {k} was settled as', 'if False:\n            raise gl.vm.UserError(f"day {k} was settled as'),
    ("an unsettled day may be claimed", 'if not d["settled"]:\n            raise gl.vm.UserError(f"day {k} is not settled yet")', 'if False:\n            raise gl.vm.UserError(f"day {k} is not settled yet")'),
    ("a day without fills may be claimed", 'if not any(o["result"] == "FILLED" for o in orders):\n            raise gl.vm.UserError(f"day {k} has no filled order',
     'if False:\n            raise gl.vm.UserError(f"day {k} has no filled order'),
    ("claim window end included", "if not w0 <= now < w1:", "if not w0 <= now <= w1:"),
    ("a closed day may be claimed again", 'if old is not None and old["status"] != "LAPSED":', 'if old is not None and old["status"] in ("OPEN", "RULED", "APPEALED", "APPEAL_DECIDED"):'),
    ("no re-filing after a late lapse", 'w1 = max(w0 + pol["claim_window"] * 60, old["refile_until"] if old is not None else 0)', 'w1 = w0 + pol["claim_window"] * 60'),
    ("a non-correction admitted", 'if r["kind"] != "CORRECTED":\n        return "N_NOT_CORRECTION"', 'if False:\n        return "N_NOT_CORRECTION"'),
    ("previous NAV not checked", 'if r["prev"] != decided:\n        return "NOT_DECIDED_NAV"', 'if False:\n        return "NOT_DECIDED_NAV"'),
    ("materiality not checked", 'if not _material(r["prev"], r["nav"], pol["tolerance_bps"]):', "if False:"),
    ("materiality strict", "return abs(prev - new) * 10000 >= bps * new", "return abs(prev - new) * 10000 > bps * new"),
    ("materiality on the struck NAV", "return abs(prev - new) * 10000 >= bps * new", "return abs(prev - new) * 10000 >= bps * prev"),
    ("no-investor-loss not checked", 'if not any(ln["payable"] for ln in lines):\n        return "NO_INVESTOR_LOSS"', 'if False:\n        return "NO_INVESTOR_LOSS"'),
    ("R9 off", 'return _no("N_OTHER_FIGURE") if _other_figure(t, lines, nav_line) else r', "return r"),
    ("R9 skips other ISIN lines", "        if ln == nav_line:\n            continue\n        s = _blank(", "        if ln == nav_line or _isins(ln):\n            continue\n        s = _blank("),
    ("R9 misses a label before the number", "if _number_value(s[a:b], fmt) is not None or _label_after(s, b) >= 0 or _label_before(s, a):",
     "if _number_value(s[a:b], fmt) is not None or _label_after(s, b) >= 0:"),
    ("R9 misses labelled figures", "if _number_value(s[a:b], fmt) is not None or _label_after(s, b) >= 0 or _label_before(s, a):",
     "if _number_value(s[a:b], fmt) is not None:"),
    ("R9 misses unlabelled figures", "if _number_value(s[a:b], fmt) is not None or _label_after(s, b) >= 0 or _label_before(s, a):",
     "if _label_after(s, b) >= 0 or _label_before(s, a):"),
    ("statement kept after a lapse", '"statement": "" if lapses else st,', '"statement": st,'),
    ("party texts kept after a lapse", '"no_texts": lapses > 0,', '"no_texts": False,'),
    ("claim bond not taken", 'self._take_bond(me, bond, "claim bond")', "pass"),
    ("live claims not counted", "self.live_claims = u256(int(self.live_claims) + 1)", "pass"),
    # the answer
    ("anyone answers", 'if gl.message.sender_address.as_hex.lower() != self.manager:\n            raise gl.vm.UserError("only the manager can answer a claim")',
     'if False:\n            raise gl.vm.UserError("only the manager can answer a claim")'),
    ("answered twice", 'if c["answered_at"]:\n            raise gl.vm.UserError("the claim is already answered")', 'if False:\n            raise gl.vm.UserError("the claim is already answered")'),
    ("answered after the window", 'if now >= c["filed_at"] + pol["response_window"] * 60:\n            raise gl.vm.UserError(f"the response window closed',
     'if False:\n            raise gl.vm.UserError(f"the response window closed'),
    ("answered after a lapse", 'if c["no_texts"]:\n            raise gl.vm.UserError("this claim was filed again', 'if False:\n            raise gl.vm.UserError("this claim was filed again'),
    ("party text keeps runs of '='", '    while "==" in v:\n        v = v.replace("==", "=")\n', ""),
    ("zero-width characters kept", "    for z in ZERO_WIDTH + BIDI:\n        v = v.replace(z, \"\")\n", ""),
    ("direction overrides kept", "for z in ZERO_WIDTH + BIDI:", "for z in ZERO_WIDTH:"),
    ("control characters kept", 'v = "".join(c if ord(c) >= 32 and not 127 <= ord(c) <= 159 else " " for c in v)', "v = v"),
    ("C1 controls kept", 'v = "".join(c if ord(c) >= 32 and not 127 <= ord(c) <= 159 else " " for c in v)', 'v = "".join(c if ord(c) >= 32 and ord(c) != 127 else " " for c in v)'),
    # the ruling
    ("ruled before the answer window ends", 'if now < start:\n            raise gl.vm.UserError(f"the manager may answer until', 'if False:\n            raise gl.vm.UserError(f"the manager may answer until'),
    ("ruled after the deadline", 'if now >= end:\n            raise gl.vm.UserError(f"the ruling deadline passed', 'if False:\n            raise gl.vm.UserError(f"the ruling deadline passed'),
    ("a NONE binds", 'if r["kind"] == "NONE":\n            self._log_none(c, {"at": now, "by": by, "stage": "ruling"', 'if False:\n            self._log_none(c, {"at": now, "by": by, "stage": "ruling"'),
    ("UNCLEAR read as NOT_ERROR", '"UNCLEAR": "UNCLEAR"}', '"UNCLEAR": "NOT_ERROR"}'),
    ("ruling mark not posted", 'self._post_claim(k, "ruling", _claim_hash(k, c, "ruling"))\n        self._save_claim(k, c)\n        return {"ok": True, "day": k, "status": "RULED"',
     'self._save_claim(k, c)\n        return {"ok": True, "day": k, "status": "RULED"'),
    ("changed figures accepted", 'if r["nav"] != new or r["prev"] != prev:\n        return _ruling_none("N_CHANGED")', 'if False:\n        return _ruling_none("N_CHANGED")'),
    ("a non-correction ruled", 'if r["kind"] != "CORRECTED":\n        return _ruling_none("N_NOT_CORRECTION")', 'if False:\n        return _ruling_none("N_NOT_CORRECTION")'),
    ("an unreadable answer read as UNCLEAR", 'if v is None:\n        return _ruling_none("N_JUDGMENT")', 'if v is None:\n        v = "UNCLEAR"'),
    ("validator ignores the verdict", 'return all(leader[x] == mine[x] for x in ("kind", "verdict", "reason", "nav", "prev", "date"))',
     'return all(leader[x] == mine[x] for x in ("kind", "reason", "nav", "prev", "date"))'),
    ("validator accepts any NONE", 'return all(leader[x] == mine[x] for x in ("kind", "verdict", "reason", "nav", "prev", "date"))',
     'return leader["kind"] == "NONE" or all(leader[x] == mine[x] for x in ("kind", "verdict", "reason", "nav", "prev", "date"))'),
    ("verdict found inside prose", "return tok if tok in VERDICTS else None", "return next((v for v in VERDICTS if v in tok), None)"),
    ("appeal statement replaces the others", 'out.append((f"APPEAL STATEMENT BY THE {a[\'role\'].upper()}", a["statement"]))',
     'out = [(f"APPEAL STATEMENT BY THE {a[\'role\'].upper()}", a["statement"])]'),
    ("party texts sent after a lapse", 'if c["no_texts"]:\n            out = []', 'if False:\n            out = []'),
    # lapse
    ("lapsed early", 'if now < end:\n            raise gl.vm.UserError(f"the claim can be ruled until', 'if False:\n            raise gl.vm.UserError(f"the claim can be ruled until'),
    ("a lapse keeps the bond", 'self._pay_bond(c["claimant"], int(c["claim_bond"]))\n        d = self._day(k)', 'd = self._day(k)'),
    ("no re-filing window after a lapse", 'c["refile_until"] = max(d["settled_at"] + pol["claim_window"] * 60, now + pol["ruling_window"] * 60)', 'c["refile_until"] = 0'),
    ("the reserve horizon not extended at a lapse", 'self.claimable_until = u256(max(int(self.claimable_until), c["refile_until"]))', "pass"),
    # the appeal
    ("anyone appeals a payout", 'if me != self.manager:\n                raise gl.vm.UserError("only the manager can appeal', 'if False:\n                raise gl.vm.UserError("only the manager can appeal'),
    ("the manager appeals a refusal", 'if me == self.manager:\n                raise gl.vm.UserError("the manager cannot appeal', 'if False:\n                raise gl.vm.UserError("the manager cannot appeal'),
    ("investors in the claimant's half", 'elif now < half:\n                raise gl.vm.UserError(f"the claimant alone may appeal until', 'elif False:\n                raise gl.vm.UserError(f"the claimant alone may appeal until'),
    ("outsiders may appeal", 'elif not self._filled_on(k, me):\n                raise', 'elif False:\n                raise'),
    ("a refunded order counts as filled", 'if j is not None and json.loads(self.order_book[f"{k}:{int(j) - 1}"])["result"] == "FILLED":', "if j is not None:"),
    ("the half is the whole window", 'half, end = c["ruling"]["at"], c["ruling"]["at"] + pol["appeal_window"] * 30,', 'half, end = c["ruling"]["at"], c["ruling"]["at"] + pol["appeal_window"] * 60,'),
    ("appeal window end included", 'if not ra <= now < end:\n            raise gl.vm.UserError(f"the appeal window closed', 'if not ra <= now <= end:\n            raise gl.vm.UserError(f"the appeal window closed'),
    ("appeal bond not taken", 'self._take_bond(me, bond, "appeal bond")', "pass"),
    ("appeal ruled after its deadline", 'if now >= end:\n            raise gl.vm.UserError(f"the appeal ruling deadline passed', 'if False:\n            raise gl.vm.UserError(f"the appeal ruling deadline passed'),
    ("an appeal NONE binds", 'if r["kind"] == "NONE":\n            self._log_none(c, {"at": now, "by": by, "stage": "appeal"', 'if False:\n            self._log_none(c, {"at": now, "by": by, "stage": "appeal"'),
    ("appeal mark not posted", 'self._post_claim(k, "appeal", _claim_hash(k, c, "appeal"))\n        self._save_claim(k, c)\n        final =', 'self._save_claim(k, c)\n        final ='),
    ("appeal lapsed early", 'if now < end:\n            raise gl.vm.UserError(f"the appeal can be ruled until', 'if False:\n            raise gl.vm.UserError(f"the appeal can be ruled until'),
    # closing and the bonds
    ("closed inside the appeal window", 'if now < end:\n                raise gl.vm.UserError(f"the appeal window is open until', 'if False:\n                raise gl.vm.UserError(f"the appeal window is open until'),
    ("closed without finality", 'if not c["marks"]["ruling"] or (a is not None and a["ruled_at"] and not c["marks"]["appeal"]):', "if False:"),
    ("closed without the appeal's finality", 'if not c["marks"]["ruling"] or (a is not None and a["ruled_at"] and not c["marks"]["appeal"]):', 'if not c["marks"]["ruling"]:'),
    ("the appeal ruling ignored", 'final = OUTCOME_OF[av] if av in ("ERROR", "NOT_ERROR") else first', "final = first"),
    ("an UNCLEAR appeal overturns", 'final = OUTCOME_OF[av] if av in ("ERROR", "NOT_ERROR") else first', "final = OUTCOME_OF[av] if av in VERDICTS else first"),
    ("claim bond to the manager after a first UNCLEAR", 'cb_to = M if (final == "NOT_ERROR" and first != "UNCLEAR") else C', 'cb_to = M if final == "NOT_ERROR" else C'),
    ("claim bond always back to the claimant", 'cb_to = M if (final == "NOT_ERROR" and first != "UNCLEAR") else C', "cb_to = C"),
    ("a losing manager's appeal bond back", 'if ruled and a["role"] == "manager" and av == "ERROR":\n                ab_to = C', 'if False:\n                ab_to = C'),
    ("a losing appellant's bond back", 'elif ruled and a["role"] != "manager" and av == "NOT_ERROR":\n                ab_to = M', 'elif False:\n                ab_to = M'),
    ("reward always to the claimant", 'reward_to = a["by"] if (ruled and a["role"] != "manager" and av == "ERROR") else C', "reward_to = C"),
    ("reward to an appealing manager", 'reward_to = a["by"] if (ruled and a["role"] != "manager" and av == "ERROR") else C', 'reward_to = a["by"] if (ruled and av == "ERROR") else C'),
    ("live claims not released at close", 'self.live_claims = u256(int(self.live_claims) - 1)\n        out = {"ok": True, "day": k, "status": "CLOSED"', 'out = {"ok": True, "day": k, "status": "CLOSED"'),
    ("paid at once although others are owed", "if int(self.owed_head) == int(self.owed_tail) and int(self.error_reserve_wei) >= tier:", "if int(self.error_reserve_wei) >= tier:"),
    ("the fund's line not owed", "self.pool_due_wei = u256(int(self.pool_due_wei) + pool_line)", "pass"),
    ("lines at the de minimis counted", 'tier = sum(int(ln["owed"]) for ln in lines if ln["payable"]) + reward', 'tier = sum(int(ln["owed"]) for ln in lines) + reward'),
    ("no finder reward", 'reward = int(pol["finder_reward_wei"])', "reward = 0"),
    # compensation
    ("subscription direction flipped", "            if qw > qc:\n                owed = n * (qw - qc)", "            if qw < qc:\n                owed = n * (qc - qw)"),
    ("redemption direction flipped", "            if qw < qc:\n                owed = n * (qc - qw)\n                lines.append({\"i\": o[\"i\"], \"who\": o[\"who\"], \"side\": \"R\"",
     "            if qw > qc:\n                owed = n * (qw - qc)\n                lines.append({\"i\": o[\"i\"], \"who\": o[\"who\"], \"side\": \"R\""),
    ("de minimis paid at equality", '"side": "S", "owed": str(owed), "payable": owed > de_minimis}', '"side": "S", "owed": str(owed), "payable": owed >= de_minimis}'),
    ("de minimis paid at equality on redemptions", '"side": "R", "owed": str(owed), "payable": owed > de_minimis}', '"side": "R", "owed": str(owed), "payable": owed >= de_minimis}'),
    ("refunded and returned orders compensated", 'if o["result"] != "FILLED":\n            continue', 'if False:\n            continue'),
    ("price unit off by ten", "qw, qc = prev * 10 ** (12 - decimals), new * 10 ** (12 - decimals)", "qw, qc = prev * 10 ** (11 - decimals), new * 10 ** (11 - decimals)"),
    # the owed queue
    ("no cap on claims paid per call", "while int(self.owed_head) < int(self.owed_tail) and n < OWED_PER_CALL:", "while int(self.owed_head) < int(self.owed_tail):"),
    ("an unfunded head paid anyway", 'if int(self.error_reserve_wei) < int(c["tier"]):\n                break', 'if False:\n                break'),
    ("the fund's line before investors", "if int(self.owed_head) == int(self.owed_tail) and int(self.pool_due_wei) > 0:", "if int(self.pool_due_wei) > 0:"),
    ("floor not kept while dealing", 'floor = int(pol["min_error_reserve_wei"]) if _open_day(t, now) is not None else 0', "floor = 0"),
    ("floor kept after the last cut-off", 'floor = int(pol["min_error_reserve_wei"]) if _open_day(t, now) is not None else 0', 'floor = int(pol["min_error_reserve_wei"])'),
    ("investor tier not paid", '            if ln["payable"]:\n                self._credit(ln["who"], int(ln["owed"]))', '            if False:\n                self._credit(ln["who"], int(ln["owed"]))'),
    # finality
    ("anyone marks finality", 'if gl.message.sender_address != gl.message.contract_address:\n            raise gl.vm.UserError("only this contract can mark finality: the network delivers the message once the transaction is finalized")\n        k = _as_int(day, "day")\n        c = self._claim(k)',
     'if False:\n            raise gl.vm.UserError("only this contract can mark finality: the network delivers the message once the transaction is finalized")\n        k = _as_int(day, "day")\n        c = self._claim(k)'),
    ("any hash marks the ruling", 'and not c["marks"]["ruling"] and h == _claim_hash(k, c, "ruling"):', 'and not c["marks"]["ruling"]:'),
    ("any hash marks the appeal", 'and h == _claim_hash(k, c, "appeal")):', "):"),
    ("every NONE kept", 'if len(c["nones"]) > MAX_NONES_KEPT:', "if False:"),
    ("a leader's figures not checked", 'or r.get("nav") != new or r.get("prev") != prev:', ":"),
    ("claimable lists closed windows", "            if now >= until:\n                continue", "            if False:\n                continue"),
    ("claimable lists days without a fill", 'if not d["settled"] or d["status"] != "FINAL" or not d.get("filled"):', 'if not d["settled"] or d["status"] != "FINAL":'),
]


def run(i, label, src, old, new, tmp, env):
    path = tmp / f"mutant_{i:03d}.py"
    path.write_text(src.replace(old, new))
    r = subprocess.run([sys.executable, "-m", "pytest", *TESTS, "-q", "-x", "-p", "no:cacheprovider"],
                       cwd=ROOT, env={**env, "ND_CONTRACT_V2": str(path)}, capture_output=True, text=True)
    return i, label, r.returncode != 0


def main() -> int:
    args = sys.argv[1:]
    jobs = int(args[args.index("--jobs") + 1]) if "--jobs" in args else 4
    only = [a for a in args if a.isdigit() and (args.index(a) == 0 or args[args.index(a) - 1] != "--jobs")]
    src = (ROOT / SRC).read_text()
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    tmp = Path(tempfile.mkdtemp(prefix="nd2-mutants-"))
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
        (ROOT / "examples" / "mutation-result-v2.txt").write_text("\n".join(l for _o, l in lines) + "\n" + summary + "\n")
    return 0 if caught == len(lines) else 1


if __name__ == "__main__":
    sys.exit(main())
