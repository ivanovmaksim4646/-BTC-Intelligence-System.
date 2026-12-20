# Research #35 — three management policies with broad market comparison
Research only. No live bot changes. Same frozen annual OKX BTC-USDT-SWAP dates, 14 bps costs, 1% risk and 5x cap as #34. Baseline #32 exact parity and #34 no-deviation core parity required before comparisons.
A: keep pending limits despite opposing Shift; retain continuation trailing once open.
B: keep pending limits; move stop to nominal entry once after confirmed opposing M15 Shift while favorable (M5 only near FTA), effective from next bar; costs remain.
C: keep pending limits; fixed original SL/TP, no moves.
Each policy compared with broad market-first/limit fallback, and without the deviation module. Market at the first executable M5 open following original latency and only with valid geometry, RR >= 2 net, known FTA and latency invalidation checks. Native range-market admission without a limit zone retained for previously uncovered decision times. No target-before-entry lookahead. Market fallback is decided at that open so no fill at earlier prices is assumed.
Paired audit of 24 canceled and 36 missed-TP plans is separate from the portfolio PnL. Control uses identical inputs and one active order at once.
