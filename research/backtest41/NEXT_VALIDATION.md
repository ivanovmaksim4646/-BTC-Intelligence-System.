# Next research iteration — acceptance specification
Preserve production Claude and frozen controls. Do not treat #41 HTF veto as a full strategy implementation.

1. Compare every candidate against available user-labelled journal examples and chart evidence, using timestamp and structure rather than exact exchange price. Record unknown labels separately. Include winners, losers, missed and cancelled entries.
2. FTA: reject entry inside active opposing POI until invalidated by the appropriate closed candle; distinguish proximity from overlap. Recompute net RR after costs. Do not invent a universal distance threshold.
3. Shift: require a documented structural break after liquidity or HTF POI; M5 only for valid contextual refinement, not global bias. Record broken pivot and confirmation time.
4. Range and Inside Bar: reuse existing labelled examples and detectors; verify parent range, EQ, boundary reactions and deviation, and IB context before expanding admission. Do not infer correctness from PnL alone.
5. Missed limits: compare original limit with causal market entry after confirmation and fresh POI retest; do not enter retrospectively or after target is reached. Recalculate structural SL and RR >=2.
6. Management: compare continuation-shift BE and structural trailing against frozen control; record MFE, realized R and profitable trades displaced. No hindsight exits.
7. Momentum: distinguish exhaustion/compression from directional confirmation; use only available closed candles and contemporaneous flow, no invented historical delta.
8. Test modules individually then jointly on identical annual periods with fees/slippage, no lookahead, and independent validation. Report count, WR, PF, net PnL, drawdown and per-model attribution. Aim >=130 valid closed trades/year without sacrificing quality; do not force count. No production promotion without validation.

Status: specification only; implementation and results of these additional modules are not yet established.
