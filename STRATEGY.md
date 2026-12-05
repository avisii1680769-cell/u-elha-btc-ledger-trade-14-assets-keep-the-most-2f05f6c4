# BTC Ledger: causal trend following with drawdown brakes

## Parameters

All assets use identical parameters; no asset-specific or practice-price rules.

| Parameter | Value |
| --- | ---: |
| Fast / slow EMA | 8 / 32 observed closes (2h / 8h without gaps) |
| Warmup | 32 observed closes per asset |
| Confirmation | fast EMA > slow EMA × 1.003 (strict) |
| Entry size | 20% of total holdings per asset |
| Maximum positions | 3; one per ETH, SOL, RAY |
| Trailing close stop | 2.50% below highest close since entry |
| Global equity drawdown brake | >4.00% from equity peak |
| Cooldown | 16 fifteen-minute steps from detection |
| Horizon | 288 scheduled steps; no buys in last four steps |
| Fee | 30 basis points per fill and terminal liquidation |

EMAs are seeded with the first close and updated by
`ema = floor((2 * close * 10^9 + (period - 1) * ema) / (period + 1))`.
This retains sub-pBTC EMA precision using integers, even for low-priced assets.
Full close histories, quantities, prices, balances and threshold comparisons
use exact integers. There is no randomness, clock, network, model, external
runtime data, or environment configuration.

## Signals and exits

After warmup, buy only on a fresh transition from unconfirmed to confirmed
uptrend, when flat, out of cooldown and with sufficient unreserved BTC.
The first confirmed state at warmup counts as fresh. Holding an asset never
causes another buy. Each entry spends 20% of current total holdings, leaving
roughly 40% in BTC when all three enter near one another. Price movements
can change these weights; there is no periodic rebalancing.

Sell 100% of total holdings' worth, capped by the position, when fast EMA
falls below slow EMA, the trailing stop triggers, or global liquidation is
active. With the strategy's BTC buffer this closes the entire position.
The entry open initializes the trailing reference; subsequent closes raise it.
The stop uses closes, not the informational high/low ratio extremes.

Track equity peaks at completed steps. Check current, fully reconstructible
line equity against that peak too, allowing earlier braking within a step.
On a breach, flag all positions for liquidation on their next available
lines and block new buys for 16 steps. Missing lines can delay an exit. A
brake episode ends only after cooldown, all positions are flat, and all
orders have resolved; reset the risk peak then to avoid repeatedly braking
against an unrecoverable old peak. Signals continue updating during cooldown;
re-entry requires a new confirmation transition after the block ends.

## Exact ledger and causal limitation

A buy reserves `floor(E * pct / 100)` but debits BTC only at its next-step
fill. Quantity is `floor(floor(spend * 9970 / 10000) * 10^12 / open)`.
A zero quantity spends nothing. Sell proceeds are
`floor(floor(qty * open / 10^12) * 9970 / 10000)`.
Reservations prevent overlapping buys from spending the same BTC.

The harness fills **all** previous orders before the first line of a step;
the bot only learns each open on that asset's line. Consequently, exact
instantaneous equity is unknowable on earlier lines while later assets'
previous orders remain unresolved. The bot explicitly holds new buys in
that situation. It can still exit a known current position with sell 100.
Once the relevant opens arrive, integer balances and positions match the
independent replay exactly. No future open is guessed or read ahead.

A pending order fills only when its asset appears exactly 900,000 ms later.
Passing its rank within a step, or passing its due timestamp, proves a gap
and cancels it without balance changes. Before advancing a timestamp, cancel
unobserved overdue orders and finish the previous step's equity mark.
Accepted new orders at the current timestamp remain reserved for next step.

No order is emitted on or after the terminal scheduled step. The published
practice/final schedules provide only the terminal timestamp, including when
the first candle is missing; they never affect signals. Synthetic windows
outside those schedules use 288 steps from the first observation. Arbitrary
shorter streams have no announced horizon: EOF cannot be predicted, so their
last orders may remain unfilled, exactly as in the replay rules.

Malformed, duplicate-key, invalid-price, duplicate-asset, off-grid and
backwards lines answer hold without state changes. stdout contains one
compact JSON answer per input line, flushed immediately. EOF exits promptly.

## Parameter selection and practice results

Considered 12 combinations: EMA pairs 8/32, 12/48 and 16/64; confirmation
15 or 30 bps; allocation 20% or 30%. Stops, brake and cooldown stayed at the
brief's defaults. The original 12/48, 15 bps, 30% variant scored
993,940,660,474 pBTC, already above the momentum baseline. Selected 8/32,
30 bps, 20% for less fee churn, responsiveness and lower gap exposure.
The practice-best 16/64, 30 bps, 30% variant scored 1,012,761,141,403,
but its whipsaw score was only 919,784,660,415 versus the selected variant's
992,697,015,730. The selected variant is intentionally not practice-optimal.
One short practice window cannot establish unseen-window profitability.

Practice: 288 steps, 864 lines, 2026-12-01 00:15Z to 2026-12-04 00:00Z.

| Bot | Final BTC | Worst drawdown (floored ppm) | Score (pBTC) | Fills | Rejected |
| --- | ---: | ---: | ---: | ---: | ---: |
| Selected bot | 1.014411891267 | 10,300 | 1,003,963,399,369 | 13 | 0 |
| Kit momentum-python | 0.787967223127 | 212,032 | 620,892,344,722 | 440 | 3 |
| Hold | 1.000000000000 | 0 | 1,000,000,000,000 | 0 | 0 |

Exact worst-step ratio: `990460474540 / 1000768438206`.
Score is `floor(1014411891267 * 990460474540 / 1000768438206)`.
Hold has no filled trade and would not be prize eligible.

## Stress and verification

All five deterministic synthetic cases have 288 steps and 864 valid replies,
zero rejected orders, identical stdout across two subprocess runs, and no
crashes. Tests also compare internal accounting against independent replay
with missing assets and whole missing steps.

| Scenario | Final BTC | Worst drawdown (ppm) | Score (pBTC) | Fills |
| --- | ---: | ---: | ---: | ---: |
| Steady uptrend | 1.215248853031 | 2,014 | 1,212,800,689,027 | 3 |
| Steady downtrend | 1.000000000000 | 0 | 1,000,000,000,000 | 0 |
| Sideways chop | 1.000000000000 | 0 | 1,000,000,000,000 | 0 |
| Crash + recovery | 1.000046965813 | 277,240 | 722,793,775,428 | 9 |
| Whipsaw | 1.010215069597 | 17,340 | 992,697,015,730 | 36 |

The crash fixture gaps from factor 12,380 to 7,000 at the next open: about
43.46% in one step. Its 27.724% portfolio drawdown is below the test's 30%
bound, but far above the 4% brake threshold. Stops and brakes **cannot**
guarantee a drawdown cap when orders execute at a later open; the BTC buffer
reduces exposure, it does not remove gap risk. Downtrend/chop intentionally
stay in BTC; a no-trade final window would fail the competition's minimum
trade bar. No forced losing trade is added just to satisfy that bar.

Practice stdout SHA-256:
`fc2582e8ca295d88e30a9335b2bbaee458cd807a5fba5316c918304081e948c2`.
Official `grade-local --driver process` finished valid and reproduced at L1;
all seven compared ledger metrics match independent replay exactly. The
local machine uses Python 3.12.3 and Node 24.22.1, while the server pins Python
3.13.17 and its own Node version. Process grading has no container image
digest. No transcript bundle was supplied for this local check, so its
reward eligibility reports `no_transcripts` / `cost_unpriced`; the parent
must attach the recorded build transcript before any future submission.

Verification commands and output locations are in README.md. Runtime never
reads these reports. Every generated artifact is kept under `/tmp`.
