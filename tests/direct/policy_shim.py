"""pytest plugin: run v1's tests against v2 with an error policy in every fund's
terms (design note v4, section 12: "all v1 tests on v2 ... with one").

    ND_CONTRACT=contracts/nav_desk_v2.py PYTHONPATH=. python -m pytest \
        tests/direct/test_reading.py tests/direct/test_desk.py tests/direct/test_pages.py -p tests.direct.policy_shim

The policy has a floor of 0, so no reserve is needed and v1's flows are
unchanged; the error-notice template is derived from each fund's own notice
template (same host, a different path), so it is valid for every fund v1's
tests deploy.
"""
from tests.direct import common

_terms = common.terms


def _policy(url_template: str) -> dict:
    from tests.direct.common_v2 import POLICY
    return {**POLICY, "min_error_reserve_wei": "0", "finder_reward_wei": "0",
            "error_url_template": url_template.replace("{k}", "error-{k}", 1)}


def terms_with_policy(**over) -> dict:
    t = _terms(**over)
    if "error_policy" not in t:
        t["error_policy"] = _policy(t["url_template"])
    return t


common.terms = terms_with_policy
