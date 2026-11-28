# NAV Desk — design note v4 (Sat 28 Nov 2026, 11:15 Dubai)

Replaces v3. Applies the design review (verdict "go after changes": 4 blockers, 12 important, minor) in full. Project for the week-48 Projects slot; submit by Sun 29 Nov 21:00 Dubai (deadline Mon 30 Nov 03:59 Dubai). Repo brilliantnodes/nav-desk; site https://nav-desk.brilliantnodes.com.

## 1. One line and framing
A tokenized fund's orders are filled at the next published NAV per share. Five validators each read the administrator's public NAV notice for the dealing day; code applies the fund's dealing rules (forward pricing, suspension, correction, netting, equal treatment); the model only copies lines, and its copy must equal the page. Never "AI reads the NAV and settles the fund".
- Differs from NAV feeds (for example Chainlink NAV data): no integration with the administrator; the public notice is read including the wording a feed does not carry (estimated, suspended, corrected); the dealing rules are on chain.
- Builds on our accepted ReportReader (reads NAV per share as a figure); NAV Desk runs the dealing cycle around such a reading.
- Exactness: validators agree exactly on every value that moves money (our MeterReader v1 was rejected for a tolerance).
- Challenge path: during the correction window anyone can make validators read the notice again, at their own cost; decided contrary evidence re-prices or refunds. GEN at stake: locked subscriptions and the fund's cash pool. Settlement is gated on finality. Protocol appeals (genlayer-js `appealTransaction`) are the next step on Bradbury; Studio finalizes in 1–2 s, so they are not shown live (said plainly).

## 2. Scope v1
In: one fund per deployment; a periodic calendar; subscribe and redeem on the open day; strike, confirm (correction window), close, settle; suspension, correction, conflict and undecided refunds; one cash pool with a floor; exact integer settlement; pull payments; totals; finality marks; live page; Studio live runs.
Out (Milestones, stated): cancel; redemption gate with pro-rata lots and carry-forward; two NAV sources; share transfers; distribution classes and swing pricing; stablecoin settlement on an EVM chain; Bradbury deployment.
Registered funds in v1: accumulation share classes with no swing pricing (stated limit).

## 3. Terms (frozen at deploy)
Fund name; share-class ISIN (QZ prefix, check digit verified); class name; administrator name as printed in the first 8 lines of its notices; notice URL template (fills k and the dealing date); number format (decimal separator; thousands separator none or the other of "," and "."; exact printed decimals d, 2 ≤ d ≤ 6); currency label "test GEN" (1 test GEN stands for 1 unit of the fund's currency); share unit = micro-shares (10^-6 share); minimum subscription (try contract 1 GEN), minimum redemption (0.1 share); max 40 orders per day; pool floor F; release allowed (try contract: disabled); manager = deployer.
Calendar rule: day k = 0 … K−1 has the dealing date D0 + k calendar days and real UTC times t0 + k·P + offsets: cut_off (+0), publish (+o_pub), strike_close (+o_sc), confirm_open (+o_co), confirm_close (+o_cc). Constraints: P ≥ 10 min; 1 min ≤ o_pub < o_sc ≤ o_co < o_cc ≤ 7·P; t0 ≥ deploy time + 10 min. Try contract: P = 20 min, o_pub 2, o_sc 8, o_co 8, o_cc 14 min, K = 5,000 (about 69 days). Real-world example in the README: daily dealing, NAV published T+1, correction window to T+3.

## 4. Clock and the open day
Every window check uses clock = max(stored clock, transaction timestamp); the clock never runs back; no method takes a time argument. Forward pricing rests on the network stamping a transaction at send time (measured on Studio; to re-check on Bradbury; stated assumption).
The open day k* is the smallest k with cut_off_k > clock. Orders go only to k*, so days with orders are in increasing order.

## 5. Methods
- `subscribe()` payable: to day k*; amount ≥ minimum; one subscription per investor per day; day not full. Otherwise refused and the payment credited back (payable methods never raise).
- `redeem(shares)`: to day k*; shares ≥ minimum and ≤ free shares; one redemption per investor per day; day not full. Locks the shares.
- `post_reserve()` payable: manager; adds to the pool R.
- `release(amount)`: manager; only if release is allowed, R − amount ≥ F, and no day with orders is past its cut-off and unsettled.
- `strike(day)`: anyone; publish ≤ clock < strike_close; day has orders and is OPEN (no decision yet). Reading (§6), outcomes (§7).
- `confirm(day)`: anyone; confirm_open ≤ clock < confirm_close; day STRUCK. Reading, outcomes (§7).
- `close(day)`: anyone; decides by time only: an OPEN day whose strike_close passed → UNDECIDED; a STRUCK day whose confirm_close passed → FINAL(N1). Posts its own finality mark.
- `settle_next()`: anyone; settles the earliest unsettled day with orders, only once that day is decided (FINAL, SUSPENDED, CONFLICT, UNDECIDED) and its deciding transaction's mark exists (and the strike's mark too when it was STRUCK).
- `remark(day)`: re-posts a lost finality mark (sister pattern).
- `withdraw(amount)`: pull payment, sent at finality (0 = all).
- Views (paginated): terms, calendar(k), day(k), orders(k, page), holdings(addr), pool, totals(), get_rules().

## 6. Reading the notice (both readings), on each validator's own render
The model is asked only to copy, verbatim, every line of the page that holds the ISIN. Nothing the model writes is stored.
- R0 Page: empty → N_DARK; over the size limit → N_TOO_LONG; the administrator's name as whole words not in the first 8 lines → N_WRONG_PAGE.
- R1 L = every line of the render holding the ISIN as a whole token (at most 12, else N_TOO_MANY). The model's copy must equal L as a multiset after normalisation, else N_INCOMPLETE. A line in L with a second valid ISIN → N_MIXED.
- R2 D = every page line (not only L) that prints the dealing date in a canonical form (DividendDeclared's date forms and whole-token matching on normalised text; year required; numeric forms only when unambiguous; "7 December" never matches inside "17 December").
- R3 Ld = L ∩ D. Empty: N_LATER if a line in L prints a later full date, else NOT_PUBLISHED. More than one line → N_MIXED. The NAV line ℓ is the one line of Ld; a second full date on ℓ → N_MIXED.
- R4 Refusal words on every line of D, anywhere on the line, brackets included (they can only refuse):
  - negation: not, no (except before a digit), never, nor, neither, without, cannot, n't;
  - conditional or modal: if, may (except the month), might, could, would, will, shall, should, subject to, pending, once, when, unless, until (except "until further notice" inside a suspension template), whether, expect*, intend*, "to be";
  - estimate family → kind ESTIMATED: estimate(s/d), estimation, est, indicative, indication, provisional(ly), preliminary, unconfirmed, draft, approx(imate)(ly), circa, flash, inav, iopv, "under review";
  - pricing adjustments → N_STATUS: swing, swung, dilution, levy, adjusted, adjustment, bid, offer, mid, spread;
  - income events → N_STATUS: ex, xd, ex-dividend, cum, dividend, distribution;
  - "unaudited" and "(unaudited)" are neutral (every dealing NAV is unaudited); "subject to audit" refuses through "subject to".
- R5 Footnote marks glued to anything on ℓ, or *, †, ‡ touching a number → N_FORMAT.
- R6 Numbers on ℓ, after removing the ISIN token and the matched date span: every run of digits with . , ' must parse exactly in the registered format with exactly d decimals and value > 0 (DividendDeclared's `_number_value`, not ReportReader's parser); a minus glyph refuses; else N_FORMAT. "test GEN" must stand next to each number (glued or one space); no other currency marker on ℓ.
- R7 Templates (contiguous, case-folded; allowed filler between parts only: per share, per unit, (of) class X, for/on <date>, ":", "=", "is"):
  - FINAL: (final | official | dealing) (nav | net asset value) [filler] NUM LABEL, with exactly 1 NUM on ℓ;
  - SUSPENDED: "dealing [in class X] suspended [for <date>] [until further notice]" or "suspension of dealing …" or "nav calculation suspended", with 0 NUM;
  - CORRECTED: (corrected | restated) (nav | net asset value) [filler] NUM LABEL "(previously" NUM [LABEL] ")", with exactly 2 NUM in that form.
  Exactly one template must match, else N_STATUS.
- R8 Clauses: split only at ; ? ! and at "." followed by a space and a letter when the word before is not an abbreviation; never at ":" or ",". The matched template and every NUM must lie in one clause; other clauses of ℓ may hold no digit and no class word, else N_STATUS.
Agreement: exact on (kind, N, prev, date) or, for a no-reading, (kind, reason); every validator recomputes from its own render.

## 7. Outcomes
- Strike: FINAL N → STRUCK(N1 = N). CORRECTED new/prev → STRUCK(N1 = new), prev recorded. SUSPENDED → SUSPENDED. ESTIMATED or no reading → nothing (retry in the window).
- Confirm (correction window): FINAL N1, or CORRECTED with new = N1 → "seen" (recorded, no change). CORRECTED with prev = N1 → FINAL(new), ends the window. SUSPENDED → SUSPENDED (refund). FINAL N ≠ N1, any other CORRECTED, or ESTIMATED → CONFLICT (refund). No reading → nothing. One correction per day; a second correction gives CONFLICT (stated).
- Close: OPEN past strike_close → UNDECIDED (refund). STRUCK past confirm_close → FINAL(N1): the published NAV stands on silence (stated limit: taking the page down cannot claw a NAV back; a correction outside the window or outside the template is not applied).
- Who calls first cannot choose: decided readings are identical for every validator, and contrary decided evidence in the window always refunds or re-prices.

## 8. Settlement (exact)
q = N · 10^(12 − d) wei per micro-share (integer for d ≤ 6).
- Subscription A: shares = A // q; cost = shares · q; refund A − cost (credited); if A < q the whole A is refunded (REFUNDED).
- Redemption S micro-shares: payout = S · q.
- C = Σ cost; P = Σ payout. Funded if P ≤ R + C: fill all; R' = R + C − P. Otherwise fill subscriptions, return all redemption shares whole, R' = R + C, day flagged "unfunded" (all-or-nothing as equal treatment; pro-rata gate is Milestone work).
- SUSPENDED / CONFLICT / UNDECIDED: every subscription refunded in full; every redemption's shares returned; R unchanged.
- Invariants asserted after every step of every test: paid_in − withdrawn = locked subscriptions + R + credited; holdings + locked redemption shares = total shares. Shares are frozen once the last day has passed (stated).
- Worked example (test table): d = 4, N = 10234, q = 1,023,400,000,000. Ann subscribes 5 GEN → 4,885,675 micro-shares, cost 4,999,999,795,000,000,000 wei, refund 205,000,000,000 wei. Bob redeems 2,000,000 micro-shares → payout 2,046,800,000,000,000,000 wei. Pool R: R' = R + 4,999,999,795,000,000,000 − 2,046,800,000,000,000,000. (Bob's shares come from an earlier day.)

## 9. Limits (README)
The administrator's page is trusted; the manager cannot be forced to invest or sell; the order book is public before the strike; pre-generated test pages expose future test NAVs in their source (moves kept small); a correction outside the window or the template is not applied; one correction per day; English templates only; accumulation classes without swing pricing only; orders capped per day (a full day refuses orders); test GEN only; not investment advice.

## 10. Try contract and page
- Notice pages for every k generated by script: deterministic NAV path with small moves; special days by a published rule: k mod 8 = 3 estimated-then-final (switch inside the strike window), 5 corrected (switch inside the confirm window), 7 suspended.
- Reviewer path (about 40–60 minutes): temporary accounts (no wallet); subscribe on the open day; strike after publish; confirm in the window or let it close; close; settle; then redeem on a later day and repeat; withdraw. The finality mark adds 1–11 minutes on Studio before settle (measured); the page says so and polls.
- Same-day netting, correction, suspension and estimated-then-final are shown in the recorded runs and the video.
- The contract address is read from a config file; a redeploy script exists in case Studio state is reset.

## 11. Live runs (Studio; four cases; JSON records code hash; README tables generated from JSON)
1. Netting day: A subscribes, B redeems (B's shares from an earlier day), exact wei matching the model script.
2. Corrected day, re-priced.
3. Suspended day, refunded.
4. Estimated-then-final.
Unfunded day, planted instruction (including one on ℓ and one closing the data block), wrong page, later date, page switched between send and render: unit tests. Any contract change after a live run means re-running every live case.

## 12. Plan and freeze (Dubai time)
- Design v4 approved: Sat 11:30. Effort High from here.
- Contract builder agent: model script + test table, contract, tests (v0.2 and v0.6), mutation, pages generator, live tool, verifier: by Sat 23:00.
- Main session in parallel: site on the nav-desk repo (GitHub Pages, custom domain), page (checker v2 code), article (practitioner voice, sourced tokenized-fund market figure), video plan.
- Code review overnight; fixes and live runs Sun by 15:00; package review Sun 18:00; submit by Sun 21:00 (about 7 hours before the deadline).
