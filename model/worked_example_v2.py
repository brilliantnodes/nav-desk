#!/usr/bin/env python3
"""NAV Desk v2's worked example (design note v4, section 8), computed from first
principles with plain integers, independent of the contract. The test suite
asserts the same figures against the contract (tests/direct/test_claims.py).

    python3 model/worked_example_v2.py
"""

D = 4  # printed decimals
TOL_BPS = 50  # 0.50%
PREV = 10234  # the NAV the day was dealt and settled at (1.0234 test GEN)


def q(nav: int) -> int:
    """Wei per micro-share for a NAV printed with D decimals."""
    return nav * 10 ** (12 - D)


def material(prev: int, new: int) -> bool:
    """Reaches or exceeds the tolerance, measured on the corrected NAV."""
    return abs(prev - new) * 10000 >= TOL_BPS * new


ann_paid = 5 * 10**18  # Ann subscribed 5 test GEN on the day
ann_shares = ann_paid // q(PREV)
bob_redeemed = 2_000_000  # micro-shares

rows = []
for new in (10198, 10180, 10290):
    row = {"new": new, "material": material(PREV, new)}
    if row["material"]:
        qw, qc = q(PREV), q(new)
        ann = ann_shares * (qw - qc) if qw > qc else 0  # overpaid subscriber
        fund_from_ann = ann_shares * (qc - qw) if qc > qw else 0  # the fund was diluted
        bob = bob_redeemed * (qc - qw) if qc > qw else 0  # underpaid redeemer
        fund_from_bob = bob_redeemed * (qw - qc) if qw > qc else 0  # the fund overpaid
        row.update(ann_owed=ann, bob_owed=bob, fund_owed=fund_from_ann + fund_from_bob)
    rows.append(row)

assert ann_shares == 4_885_675
assert rows[0] == {"new": 10198, "material": False}  # 360,000 < 509,900
assert rows[1] == {"new": 10180, "material": True, "ann_owed": 26_382_645_000_000_000, "bob_owed": 0, "fund_owed": 10_800_000_000_000_000}
assert rows[2] == {"new": 10290, "material": True, "ann_owed": 0, "bob_owed": 11_200_000_000_000_000, "fund_owed": 27_359_780_000_000_000}
assert [material(p, 10200) for p in (10251, 10250, 10149, 10150)] == [True, False, True, False]  # the boundary at equality

for r in rows:
    print(r)
print("all figures as in the design note")
