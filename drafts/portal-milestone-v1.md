# Milestone submission draft: NAV Desk v2 — NAV error claims

**Project:** NAV Desk (accepted project)

**Milestone title:** NAV error claims: bonded claims, a judged ruling with one bonded appeal, and exact compensation from a locked reserve

**One line:** When a fund's NAV turns out to have been wrong, anyone can claim with a bond; GenLayer validators read the administrator's error notice and judge it against the fund's published policy; code pays every investor who dealt at the wrong price, to the wei, from an error reserve the manager cannot withdraw while any day can still be claimed or anything is owed.

**What it adds (new money mechanics: a bonded appeal, a locked reserve, a staged first-owed queue):**
- A locked error reserve with a floor: the manager cannot withdraw it while any settled day can still be claimed, while a claim is live or while anything is owed; subscriptions stop when it falls below its floor or a claim is owed.
- Bonded claims: the claim bond and the appeal bond move into escrow and are settled by the final outcome (12-row table; 17 test cases cover every row and both lapses).
- Admission by code before any judgment: the error notice must correct the very NAV the day was dealt at, by at least the tolerance (0.5%), with an investor line above the de minimis.
- A judged ruling (ERROR / NOT_ERROR / UNCLEAR) with exact-equality consensus; a ruling binds only if each validator's own reading shows the same corrected figures; otherwise NONE, which binds nothing.
- One bonded appeal, with appeal rights split between the manager, the claimant and the day's investors.
- Exact compensation (CSSF Circular 24/856 shape: tolerance, Tables 4 and 5 directions, de minimis that never applies to the fund): investors paid first, a first-owed first-paid queue when the reserve cannot pay, the fund's line last.

**Evidence:**
- Three recorded runs on Studio (r2a, r2b, r2c), the same eleven-day script on three contracts: every case as designed in all three; 311 transactions, every one matching the chain (tools/verify_v2.py); 30 binding rulings plus 3 NONE; 99 validator votes for, 3 against, across 12 different models; deployed code identical to the repo; every payout equal to an independent computation to the wei.
- Judgment probe: 41 of 41 rulings as expected across eight notice types.
- Tests: 469 pass on GenVM v0.2 and on v0.6 (packed Bradbury build); v1's 323 tests pass on v2 with a policy; mutation check 123 of 123 caught.
- Two independent design reviews plus a confirmation pass, and an independent code review with every finding fixed and tested.
- Live try contract try2 with claimable days seeded daily; page panel for every claim action.

**Reviewer path (about 25 minutes):** see the README, "Reviewer path on try2".
