#!/usr/bin/env python3
"""Build contracts/probe_judgment.py: a throwaway Studio contract that runs NAV Desk
v2's judgment prompt, exactly as v2 builds it, on one error notice, with exact
agreement on the verdict token (design note v4, section 13: measure agreement
before relying on it).

    python3 tools/make_probe.py            writes contracts/probe_judgment.py

The functions _clean_page, _norm, _lines, _judge_prompt, _verdict and
_parse_llm_json, and the constants they use, are copied from
contracts/nav_desk_v2.py by their source text (ast), so the probe sends the
very prompt v2 sends. The probe passes no party texts: it measures the notice
and the policy alone (the case of a claim re-filed after a lapse), plus,
optionally, two fixed party texts given at the call.
"""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "contracts" / "nav_desk_v2.py"
OUT = ROOT / "contracts" / "probe_judgment.py"

FUNCS = ("_clean_page", "_norm", "_lines", "_judge_prompt", "_verdict", "_parse_llm_json")
CONSTS = ("PAGE_CHARS", "PAGE_BEGIN", "PAGE_END", "ZERO_WIDTH", "MINUS_GLYPHS", "VERDICTS")


def main():
    src = SRC.read_text()
    tree = ast.parse(src)
    header = src.splitlines()[0]
    parts = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in CONSTS for t in node.targets):
            parts.append(ast.get_source_segment(src, node))
        if isinstance(node, ast.FunctionDef) and node.name in FUNCS:
            parts.append(ast.get_source_segment(src, node))
    body = "\n\n\n".join(parts)
    OUT.write_text(f'''{header}
"""Probe: NAV Desk v2's judgment prompt on one error notice, on Studio's validators.
Built by tools/make_probe.py from contracts/nav_desk_v2.py (same prompt text).
Throwaway; test only."""

import json
from genlayer import *

{body}


class ProbeJudgment(gl.Contract):
    terms_json: str
    results: TreeMap[str, str]
    count: u256

    def __init__(self, terms_json: str):
        self.terms_json = terms_json  # {{"fund_name", "class_name", "isin", "error_policy": {{"policy_text": ...}}}}
        self.count = u256(0)

    @gl.public.write
    def judge(self, url: str, statement: str = "", answer: str = "") -> dict:
        t = json.loads(self.terms_json)
        texts = [("CLAIMANT STATEMENT", statement), ("MANAGER ANSWER", answer)] if (statement or answer) else []

        def leader_fn() -> str:
            try:
                page, too_long = _clean_page(gl.nondet.web.render(url, mode="text", wait_after_loaded="2s"))
            except Exception:
                return "NO_PAGE"
            if too_long or not _lines(page):
                return "NO_PAGE"
            try:
                v = _verdict(gl.nondet.exec_prompt(_judge_prompt(t, page, texts)))
            except Exception:
                v = None
            return v or "NO_TOKEN"

        def validator_fn(leader_result) -> bool:
            return isinstance(leader_result, gl.vm.Return) and leader_result.calldata == leader_fn()

        v = gl.vm.run_nondet_unsafe(leader_fn, validator_fn)
        i = int(self.count)
        self.results[str(i)] = json.dumps({{"url": url, "verdict": v, "texts": bool(texts)}})
        self.count = u256(i + 1)
        return {{"i": i, "verdict": v}}

    @gl.public.view
    def result(self, i: int) -> str:
        return self.results.get(str(i)) or ""
''')
    ast.parse(OUT.read_text())
    print("wrote", OUT)


if __name__ == "__main__":
    main()
