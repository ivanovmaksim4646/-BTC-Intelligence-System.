# BTC #37 expansion, 27 December 2026
Research only. No production or Telegram changes. Primary OKX BTC-USDT-SWAP history 2025-12-10 through 2026-12-10 exclusive. Verified SHA256 against original manifest and exact baseline journal ID/status parity. 14 bps combined estimated cost, 1% equity risk, 5x cap, fixed structural SL; existing OHLC ambiguity censoring and closed-equity drawdown. No funding series or tick-level fill verification. No independent old-period candle replay for these failed candidates.

Commands (paths to verified historical archives):
```
python expansion37.py HISTORY.json PROPOSAL_DIRECTORY CORE37.json MANIFEST.json expansion37-results
python refine_expansion37.py HISTORY.json PROPOSAL_DIRECTORY expansion37-results
python -m unittest test_expansion37
```
History manifest: primary archive already used in #37. Existing source #37 and #39 dependencies are retained. The M5 local pivot logic uses existing QM rules with 48-bar sweep age. A new head and close shifts create a distinct M5 episode; duplicate head/episode and occupancy restrictions stay. This is a new signal model, not an unrestricted reduction of confirmation rules. M5 local imbalance must be known, untapped and related to the confirmed QM leg. H1/H4/D1 working FVG/IFVG must predate and contain the head; ordinary FVG requires first or deeper test and no full wick fill. M5 origin depth incomplete means no admission. IB requires a confirmed mother known before sweep, one edge swept then reclaimed, and opposite edge target. Exact range route requires a unique impulse-origin parent, chronological alternation and confirmed reclaim, opposite edge TP. Near-range refinement requires a recognised POI on correct half inside a one-zone-width band, plus existing near-POI rotation observer. The near-edge model was conditional on candidates already passing the original M5 POI model; zero proposals is not a verdict on all discretionary near-edge setups. No threshold optimisation. M5 close FTA rule uses the existing 0.5 gross R threshold. All new candidates were rejected for promotion.

| Model with core #37 | Closed | WR% | PnL% | PF | realised DD% |
|---|---:|---:|---:|---:|---:|
| core |31|48.39|28.57|2.552|7.73|
| H1/H4/D1 POI + M5 QM |86|22.09|-14.58|0.772|19.88|
| alternating range sweep + M5 QM |33|45.45|26.02|2.266|8.65|
| IB + M5 QM |39|38.46|18.64|1.708|9.56|
| all three |94|20.21|-21.18|0.691|24.57|
| HTF POI + M5 QM, FTA <=0.5 gross R |47|34.04|12.97|1.386|10.47|
| near-range POI |31|48.39|28.57|2.552|7.73|
The 3439 M5 shifts produced 393 candidate records, including 337 HTF POI, 12 exact range, 44 IB. Near-range refinement produced no admitted proposal: after proximal reaction and boundary geometry, ten TF candidate checks failed rotation; counts are per check, not unique setups. Prior M5 candidates and same physical sweep on M15 may differ in episode identity; no candidate promoted, so no change to production deduplication. No claim that these rules exhaust user's setup definitions. A separate earlier local capacity/market/ momentum pilot is archived alongside current results for continuity. Momentum pilot requires independent old-period validation before promotion. Unit tests cover M15 QM parity, future-prefix invariance, and first/deeper/full-fill/missing-history cases. No isolated negative route was advanced to independent testing to conserve compute.
