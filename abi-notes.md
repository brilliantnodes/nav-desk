# NAV Desk: public methods and views (for the web page)

Contract `NavDesk` in `contracts/nav_desk.py`. Amounts of wei and micro-shares that can exceed 2^53 are returned as decimal strings; small counters as numbers. Times are unix seconds (numbers) plus `..._utc` strings "YYYY-MM-DD HH:MM" where noted. Addresses are lower-case hex. A write that is refused raises a `UserError` with a plain-English message, except the two payable methods, which never raise and return `{"ok": false, "error", "refunded"}` with the value credited back.

## Constructor

`__init__(terms_json: str)`: the terms as JSON text (at most 4,000 characters), every field required:

```
{"fund_name": str, "class_name": "Class ...", "isin": "QZ...", "administrator": str,
 "url_template": "https://.../{k}-{date}.html?t0=<unix>&p=<minutes>",
 "number_format": {"decimal_separator": "." | ",", "thousands_separator": "" | "." | ",", "decimals": 2..6},
 "currency_label": "test GEN", "dealing_date_0": "YYYY-MM-DD", "t0": "YYYY-MM-DD HH:MM",
 "period_minutes": int >= 10,
 "offsets_minutes": {"publish": int, "strike_close": int, "confirm_open": int, "confirm_close": int},
 "days": 1..20000, "min_subscription_wei": "<digits>", "min_redemption_micro": int,
 "pool_floor_wei": "<digits>", "release_allowed": bool}
```
The deployer is the manager. `t0` must be at least 10 minutes after the deploy.

## Writes

| Method | Arguments | Returns | Notes |
|---|---|---|---|
| `subscribe()` payable | value = wei | `{"ok": true, "day": int, "order": int, "dealing_date": "YYYY-MM-DD", "cut_off": "YYYY-MM-DD HH:MM", "amount": str}` or `{"ok": false, "error": str, "refunded": str}` | goes to the open day; one per investor per day; >= minimum; day not full (40) |
| `redeem(shares: int)` | micro-shares | `{"ok": true, "day", "order", "dealing_date", "cut_off", "shares": str}` | locks the shares; one per investor per day |
| `post_reserve()` payable | value = wei | `{"ok": true, "pool": str}` or `{"ok": false, "error", "refunded"}` | manager only |
| `release(amount: int)` | wei | `{"ok": true, "released": str, "pool": str}` | manager; while dealing: only if release_allowed, pool - amount >= floor, no day past its cut-off unsettled and no redemption on the open day; after the last day's correction window, with every day settled: the whole pool. Credited to the manager. Returns also `"wound_down": bool` |
| `strike(day: int)` | day k | `{"ok": true, "day", "mode": "strike", "kind", "reason", "nav": int, "prev": int, "date", "status", ...}` | publish <= clock < strike close; day OPEN. STRUCK adds `n1`, `confirm_open`, `confirm_close`; nothing decided adds `note` |
| `confirm(day: int)` | day k | `{"ok": true, "day", "mode": "confirm", "kind", "reason", "nav", "prev", "date", "status", ...}` | confirm open <= clock < confirm close; day STRUCK |
| `close(day: int)` | day k | `{"ok": true, "day", "status", "nav": int}` | OPEN after strike close: UNDECIDED; STRUCK after confirm close: FINAL |
| `settle_next()` | none | `{"ok": true, "day", "status", "unfunded": bool, "q": str, "nav": int, "cost_total": str, "payout_total": str, "funded": bool or null, "pool_before": str, "pool_after": str, "orders": int}` | the earliest unsettled day with orders; needs its finality marks |
| `remark(day: int)` | day k | `{"ok": true, "day", "posted": ["strike" and/or "decision"]}` | re-posts lost finality marks; anyone |
| `withdraw(amount: int = 0)` | wei, 0 = all | `{"ok": true, "amount": str, "left": str}` | transfer sent when the transaction is finalized |
| `mark_final(day: int, which: str, h: str)` | internal | `{"ok": bool, "day", ...}` | only the contract itself, delivered at finality |

Reading result fields (`kind`, `reason`, `nav`, `prev`, `date`): `kind` is FINAL, CORRECTED, SUSPENDED, ESTIMATED or NONE; `reason` is "" or, for NONE, one of N_DARK, N_TOO_LONG, N_WRONG_PAGE, N_TOO_MANY, N_INCOMPLETE, N_MIXED, N_LATER, NOT_PUBLISHED, N_NEGATION, N_CONDITIONAL, N_STATUS, N_FORMAT; `nav` and `prev` are integers in units of 10^-d (1.0234 with d = 4 is 10234), 0 when not applicable; `date` is the dealing date or "".

## Views

| View | Arguments | Returns |
|---|---|---|
| `terms()` | none | the frozen terms, plus `manager`, `digest` (sha256 of the canonical terms), `max_orders_per_day` |
| `calendar(k: int)` | day 0..K-1 | `{"k", "date", "cut_off", "publish", "strike_close", "confirm_open", "confirm_close", "url", "cut_off_utc", "publish_utc", "strike_close_utc", "confirm_open_utc", "confirm_close_utc"}` |
| `open_day()` | none | `{"clock": int, "open_day": int}` (-1 after the last day); by the stored clock, i.e. the last write's time: the page should compute the open day from t0 and P itself |
| `day(k: int)` | day | `{"k", "status": OPEN/STRUCK/FINAL/SUSPENDED/CONFLICT/UNDECIDED, "orders", "subs", "reds", "sub_wei": str, "red_micro": str, "struck": null or {"n1", "prev", "via", "at", "by", "corrections"}, "seen", "decided": null or {"status", "nav", "at", "by", "why"}, "correction"?: {"from", "to", "at", "by"}, "marks": {"strike": bool, "decision": bool}, "settled", "unfunded", "settlement": null or {...as settle_next}, "attempts": [up to 20 readings], "attempt_count"}`; a day without orders: `{"k", "status": "NO_ORDERS", "orders": 0}` |
| `orders(k: int, page: int = 0)` | day, page of 20 | `{"k", "orders": [{"i", "who", "side": "S"/"R", "amount": str, "result": ""/FILLED/REFUNDED/RETURNED, "shares": str, "cost": str, "refund": str, "payout": str}], "count", "page", "pages"}` |
| `days_with_orders(start: int = 0, count: int = 20)` | index range (max 50) | `{"count", "next_settle_index", "days": [k, ...]}` |
| `holdings(addr: str)` | address | `{"free": str, "locked": str, "claimable": str}` (micro-shares, micro-shares, wei) |
| `pool()` | none | `{"pool": str, "floor": str, "release_allowed": bool}` |
| `totals()` | none | `{"paid_in", "withdrawn", "locked_subscriptions", "pool", "credited", "held", "adds_up": bool, "total_shares", "locked_shares", "free_shares", "shares_add_up": bool, "orders", "readings", "days_with_orders", "days_settled"}` |
| `get_rules()` | none | the reading rules R0-R8 with every table, the outcomes and the settlement formula |

## For the page's timer

Day k: `s = t0 + k * P * 60`; cut-off `s`, publish `s + publish*60`, strike close `s + strike_close*60`, correction window `[s + confirm_open*60, s + confirm_close*60)`. The open day for a clock `c` is `0` if `c < t0`, else `floor((c - t0) / (P*60)) + 1` (none if that is >= K). Settlement needs the finality marks: on Studio they arrive some minutes after the deciding transaction (the reviewer path measured 1 to 11 minutes); poll `day(k).marks` before sending `settle_next`.
