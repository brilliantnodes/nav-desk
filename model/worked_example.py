#!/usr/bin/env python3
"""NAV Desk settlement model: exact integers only, independent of the contract.

    python3 model/worked_example.py            # print the table
    python3 model/worked_example.py --write    # also write tests/direct/arith_table.json

The output is the arithmetic test table: the direct-mode tests settle every
row through the contract and require the same wei and micro-shares, to the
unit. Row "worked-example" is design note v4 section 8:
d = 4, N = 10234, q = 1,023,400,000,000 wei per micro-share; Ann subscribes
5 GEN, Bob redeems 2,000,000 micro-shares.

Rules (design section 8):
  q = N * 10**(12 - d)       wei per micro-share (1 share = 10**6 micro-shares)
  subscription A:  shares = A // q, cost = shares * q, refund = A - cost;
                   A < q: the whole A is refunded (REFUNDED)
  redemption S:    payout = S * q
  C = sum of costs, P = sum of payouts
  funded (P <= R + C): every order filled, R' = R + C - P
  unfunded: subscriptions filled, every redemption's shares returned whole, R' = R + C
"""
import json
import sys
from pathlib import Path

G = 10**18


def q_of(nav: int, d: int) -> int:
    assert 2 <= d <= 6 and nav > 0
    return nav * 10 ** (12 - d)


def settle(nav: int, d: int, pool: int, subs: list, reds: list) -> dict:
    """subs: [(name, wei)], reds: [(name, micro_shares)]. Returns every figure."""
    q = q_of(nav, d)
    out_subs, cost_total = [], 0
    for name, a in subs:
        shares = a // q
        if shares == 0:
            out_subs.append({"who": name, "amount": str(a), "result": "REFUNDED", "shares": "0", "cost": "0", "refund": str(a)})
            continue
        cost = shares * q
        cost_total += cost
        out_subs.append({"who": name, "amount": str(a), "result": "FILLED", "shares": str(shares), "cost": str(cost), "refund": str(a - cost)})
    payout_total = sum(s * q for _n, s in reds)
    funded = payout_total <= pool + cost_total
    out_reds = []
    for name, s in reds:
        if funded:
            out_reds.append({"who": name, "shares": str(s), "result": "FILLED", "payout": str(s * q)})
        else:
            out_reds.append({"who": name, "shares": str(s), "result": "RETURNED", "payout": "0"})
    new_pool = pool + cost_total - (payout_total if funded else 0)
    # the two invariants, on the model's own numbers
    paid = sum(a for _n, a in subs)
    credited = sum(int(x["refund"]) for x in out_subs) + sum(int(x["payout"]) for x in out_reds)
    assert paid + pool == new_pool + credited
    return {"nav": nav, "decimals": d, "q": str(q), "pool_before": str(pool), "subscriptions": out_subs, "redemptions": out_reds,
            "cost_total": str(cost_total), "payout_total": str(payout_total if funded else 0), "funded": funded, "pool_after": str(new_pool)}


ROWS = [
    # name, nav, d, pool, subs, reds
    ("worked-example", 10234, 4, 3 * G, [("ann", 5 * G)], [("bob", 2_000_000)]),
    ("d2", 102, 2, 0, [("ann", 5 * G)], []),
    ("d3", 1023, 3, 0, [("ann", 5 * G + 7)], []),
    ("d5", 102345, 5, 0, [("ann", 5 * G)], []),
    ("d6", 1023456, 6, 0, [("ann", 5 * G)], []),
    ("d6-tiny-nav", 1, 6, 0, [("ann", 10**6 + 999_999)], []),
    ("a-below-q", 10234, 4, 0, [("ann", 1_023_399_999_999), ("carol", 1_023_400_000_000)], []),
    ("unfunded", 10234, 4, 0, [("ann", G)], [("bob", 2_000_000)]),
    ("exactly-funded", 10000, 4, 0, [("ann", G)], [("bob", 1_000_000)]),
    ("one-wei-short", 10000, 4, 1_000_001 * 10**12 - 1, [], [("bob", 1_000_001)]),
    ("exactly-covered-by-pool", 10000, 4, 1_000_001 * 10**12, [], [("bob", 1_000_001)]),
    ("netting-two-each", 9876, 4, 2 * G, [("ann", 3 * G), ("carol", 1_500_000_000_000_000_123)], [("bob", 1_234_567), ("dave", 100_000)]),
]


def table() -> list:
    return [{"case": name, **settle(nav, d, pool, subs, reds)} for name, nav, d, pool, subs, reds in ROWS]


def main():
    rows = table()
    we = rows[0]
    # design note v4, section 8, to the wei
    assert we["q"] == "1023400000000"
    assert we["subscriptions"][0]["shares"] == "4885675"
    assert we["subscriptions"][0]["cost"] == "4999999795000000000"
    assert we["subscriptions"][0]["refund"] == "205000000000"
    assert we["redemptions"][0]["payout"] == "2046800000000000000"
    assert int(we["pool_after"]) == 3 * G + 4_999_999_795_000_000_000 - 2_046_800_000_000_000_000
    for r in rows:
        print(f"{r['case']:18s} N={r['nav']:<8d} d={r['decimals']} q={r['q']:>16s} funded={str(r['funded']):5s} pool {r['pool_before']} -> {r['pool_after']}")
        for s in r["subscriptions"]:
            print(f"   sub {s['who']:6s} {s['amount']:>22s} wei -> {s['result']:8s} shares {s['shares']:>10s} cost {s['cost']:>22s} refund {s['refund']}")
        for s in r["redemptions"]:
            print(f"   red {s['who']:6s} {s['shares']:>10s} micro -> {s['result']:8s} payout {s['payout']}")
    if "--write" in sys.argv:
        p = Path(__file__).resolve().parents[1] / "tests" / "direct" / "arith_table.json"
        p.write_text(json.dumps(rows, indent=1) + "\n")
        print(f"written {p}")


if __name__ == "__main__":
    main()
