# Deviation recognition contract — source review 2026-12-13
Research only. Frozen #13 and main unchanged. Reviewed original user-supplied course images IMG_5972–IMG_5993 (22), not a new annual run.

## Source rules (paraphrased)
- 5972–5974: range follows strong directional impulse; its ending swing and the next completed corrective swing delimit external liquidity. Fibonacci 0/0.5/1. Not the latest arbitrary pair of local pivots. Do not shift original edges just because a deviation exceeds them.
- 5975–5976: quality reaction at midpoint adds evidence. Choppy crossings and unclear boundaries are negative examples; skip ambiguous ranges. No numerical reaction threshold specified. Current fib_range one-bar midpoint reclaim is only a proxy, not a proof.
- 5977–5980: deviation takes liquidity outside established range; opposite edge is a hypothesis, not a guaranteed outcome. Sequential sweeps of both edges are shown on the same range; repeated same-side deviations plus internal liquidity can precede opposite exit. Do not mechanically retire on first outside close or both edges. A genuine breakout/structural invalidation still requires a separate rule; course images do not give an exact numerical definition.
- 5981–5983: aggressive entry on deviation at an external POI (OB/FVG/Breaker/RB); lower-timeframe candle confirmation required; weakness factors supportive. Examples outside the range. No need to wait for reclaim for this route. Course recommends 80% near opposite edge, optional 20% runner. Do not change user's current full-TP research manager without separate approval.
- 5984–5988: conservative entry after price returns and establishes inside range, with boundary retest when outside POI response/confirmation absent. LTF Shift for more precise entry. A shift may occur before or at reclaim, but conservative admission after reclaim. No exact retest tolerance or candle count supplied.
- 5989–5993: Inside Bar mostly D1/W1; use mother candle high/low after inside candle closes, wait for sweep, then look for reversal to other edge. News is context, not a mandatory filter. Screenshot 5993 narrative appears inconsistent with diagram direction; rely on explicit symmetric rule, not weekday direction.
- User correction: H4/D1 deviation can use H1 Shift independently. M15 primary for intraday; never wait for future H1 when valid M15 entry exists. Already confirmed H1 has greater structural weight, not automatic second order. H4 Inside Bar user extension; major liquidity context from prior user rules.
- FTA independent, including D1; risk geometry matched to deviation extreme. Net RR >=2, current cost assumptions unchanged.

## Case audit
BTC Jan 13 2025: visually marked approx range 90.9k–104.6k, M15 reversal around 91.8k, sweep/SL near 89.02k, target 108546.3 (outside original boundary, separately verified liquidity needed).
WLD Oct 21–22 2026: visually marked H4 Fibonacci range approx 0.466–0.589, upper deviation, H1 shift/FVG, M15 context. Earlier deviations do not remove original range. Source BingX; OKX history only cross-venue proxy, not exact parity.
HYPE Sep 13 2026: lower range edge 76.800, H4 RB, M15 Shift/FVG; source BingX.
FIL Oct 19 2026: lower edge approx 1.012, M15 shift; opposing daily FVG approx 1.074–1.116 before TP 1.2272. Risk warning, not automatic rejection merely because trade lost. Source BingX FILUSDC perpetual.
Cases are development recognition checks, not independent performance validation. No target prices used to choose detector parameters. Positive and negative labels not sufficient alone: compare actual ranges, chronology, confirmation, origin, FTA and entry geometry before financial replay.

## Gate
No #25 annual until autonomous range detection, episode, shift, POI, FTA, and entry routes checked on raw closed candles against annotated examples, including false positives. Synthetic unit tests alone cannot pass this gate. Retain all disagreements. Do not change baseline. Cross-venue discrepancies require separate labeling.

## Backtest #25 readiness evidence (2026-12-14)
- Preserve each qualified POI with timeframe, origin, availability and freshness; do not select the first detected zone as a trading decision. RB and Breaker remain unverified until independently checked against annotated examples.
- Evaluate opposing FTA for each distinct causal observation and its own target boundary, including D1; do not reuse a first group's target for a different range. An observed candle close is not an executable limit entry. Missing history or POI type coverage is unknown, not absence of FTA.
- Before annual replay: retain per-case expected versus observed range bounds, sweep chronology, Shift, POI, FTA, actual limit price and structural invalidation, net RR and target justification. Explicitly document unresolved cases and false positives; use only information available at the decision time.
- Do not optimize to the five development examples or their PnL. Preserve frozen #13 and the current execution/management rules; MARKET experiments deferred. No annual #25 until the recognition gate above is satisfied; no main or live changes.
