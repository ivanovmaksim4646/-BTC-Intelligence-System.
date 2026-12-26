# BTC Intelligence System — аудит і переоцінка планів №39
26 грудня 2026, Europe/Warsaw. Research only. Main і Telegram Клод не змінювалися.

## Підтверджені джерела

- #36 run 50796313731, artifact 17436701772, SHA256 061d9c9ec20c8a1ba85d8440d986be5693f6d825e544255194bb68a503aa8f68. #37 run 50800832110, artifact 17437889534, SHA256 2d2e1c5c09968a574e25e0e0113ce030756a51c1875fe213cf344714478ec3f2. #38 run 50803286196, artifact 17439562551, SHA256 f137af9ce0392257c5fd2e00bb020cd073336b6a69c8dfcb6accfdf25409142e.
- #39 independent run 51925677816, frozen head 216ccdc36d06c8aeb64929daa585373670892b20, artifact 17903921037 SHA256 68e977cad44b82d0527de8a429cac413407512dd561721d2a7a723b4c54aafb2. All jobs succeeded. Historical OHLC hashes match #38 manifest. #39 compares archived IDs/statuses exactly on both intervals before testing new behavior.
- Main journal fetched from GitHub around 10:00 PL; verified current main lifecycle against research branch. Main added informational context snapshot on admission, no adaptive replacement code. No #39+ research branch found before starting #39 (branch search returned #38 as newest numbered module).
- #38 sidecar 7 unit checks, #37 5 unit checks, #39 5 and context 4 checks passed locally. Rechecked 511 archived orders on primary and 276 on older period for admission identity/terms parity. This does not establish full incremental sidecar portfolio parity.

## Historical model selection

| Study | Closed | WR | PnL | PF | Closed-equity drawdown |
|---|---:|---:|---:|---:|---:|
| #13 | 60 | 43.33% | +19.07% | 1.565 | 6.745% |
| #32 core+deviation | 34 | 55.88% | +27.97% | 2.807 | 5.10% |
| #34 core without new range route | 32 | 59.38% | +29.33% | 3.066 | 5.10% |
| #34 market addition | 37 | 51.35% | +23.96% | 2.278 | 6.05% |
| #35C fixed SL/TP | 46 | 39.13% | +23.72% | 1.780 | 8.65% |
| #36 all models | 152 | 19.08% | −32.14% | 0.693 | 37.71% |
| #37 core/fixed SL + pending FTA cancellation | 31 | 48.39% | +28.57% | 2.552 | 7.73% |
| #38 same core, separate older year | 17 | 35.29% | +3.59% | 1.319 | 2.97% |

All except #38 table rows are the 2025-12-10 to 2026-12-10 exclusive sample; compare only with same cost/management conventions. #13, #32, #34 use earlier management conventions. #38 dates 2022-10-01–2023-10-01 exclusive. Separate from #37 period but may have been used in earlier research; no prospective claim.

#36 broad inclusion creates 152 closed trades at an unacceptable loss. RB and Breaker routes account for 93 closed, 82 losses, −45.90R; original MTF_POI_QM_M15 remains +20.02R in #36. #37 tested 38 variants, no tested independent addition improved core net PnL. #38 independently checks 19 modules; only core is materially positive in both years with a nontrivial sample, still too low frequency. H1 RB gains 6.16% older year while losing 20.12% primary. Range #32 gets +1.32% (3 closed) primary, −0.76% (4 closed) older; major sweep QM (2 primary wins; 4 older canceled) is not reliable. H1/H4/D1 POI solitary routes need better context; insufficient validation is not proof that discretionary tool is inherently bad. No module combination qualifies for promotion.

## Why so few deals

#37 core: 495 proposals, 92 accepted orders, 31 closed, 3 ambiguous, 58 canceled (36 target before entry, 18 opposing M15 shift after FTA, 4 M5 shift). 384 blocked by occupancy, 17 repeats, 2 priority. Of occupied records, 358 while pending (94 unique episodes), 26 while open (7 unique, union 100). Those are candidates, not verified missed winning trades. 13 admitted signals were already past their FTA at signal decision-close; 11 canceled and 2 later won. Of the 11 already at least one gross R beyond entry, ten canceled, one won. Touch alone is not a robust cancellation rule. #34 market-only deviation adds five losses.

## User case on December 26

Actual OKX journal id 23866db51728db121341dedc, short 49,899.4, stop 50,298.38499, TP 48,171, FTA 48,985.9. M15 IFVG 49,899.4–49,983.1. Issued 05:27:22 Warsaw. Latest fetched journal at 09:56 Warsaw still pending, pre_entry_fta_bar recorded. At 10:00 Warsaw independently verified OKX closed-chart data H1 IFVG 49,477–49,652.4 and FVG 49,598–49,767.4, both H1 confirmed 05:00 Warsaw. Checked complete post-confirmation M15 history through 10:00: no touches. Current closed M5 price 49,113.9. H1 high/low structure falling, H4 rising, M15 rising. D1 candidate parent 40,762–51,126.6, H4 separate candidate 46,106.4–49,577.9, H1 separate 49,074.8–50,686. These are hypotheses only; 40 M15 bars cannot verify complete rotations. Binance screenshot is illustrative and levels differ from OKX. No trade recommendation and no change to the actual order.

## Experimental adaptive review #39

replan39.py reevaluates from closed M5, after original FTA and favorable displacement >=1 gross R. New nearest H1/H4/D1 confirmed FVG/IFVG between current price and original entry, checked no prior touches on available complete M5. Wait actual POI touch then fresh same-direction M5 shift for H1, M15 for deeper HTF origin. New stop uses reaction extreme plus 3bps pad; keep unswept original TP until a separate validated thesis supplies other targets. Recompute FTA and net RR >=2. Watch expires after 48h (arbitrary research hypothesis only). W1/D1/H4/H1 opposed structure change separately evaluated. Compare immediate cancel vs keep original pending until confirmed. Market execution earliest eligible open after 120s modeled processing latency, no future-open observation at signal time. Limit retest route uses closed shift-related FVG/IFVG. 14bps combined execution cost, 1% equity risk, 5x leverage cap. No funding series, intrabar ambiguities censored, realized-equity DD only; no tick-level guarantee or liquidity fill simulation.

| Mode | Primary closed | WR | PnL | PF | DD | Older closed | WR | PnL | PF | DD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Control | 31 | 48.39% | +28.57% | 2.552 | 7.73% | 17 | 35.29% | +3.59% | 1.319 | 2.97% |
| Cancel → market | 29 | 41.38% | +16.04% | 1.888 | 7.73% | 15 | 26.67% | −2.13% | 0.807 | 3.94% |
| Cancel → limit | 29 | 44.83% | +21.20% | 2.212 | 7.73% | 15 | 26.67% | −2.13% | 0.807 | 3.94% |
| Preserve → market | 36 | 38.89% | +17.85% | 1.759 | 8.65% | 17 | 35.29% | +3.59% | 1.319 | 2.97% |
| Preserve → limit | 35 | 42.86% | +24.33% | 2.093 | 8.65% | 17 | 35.29% | +3.59% | 1.319 | 2.97% |

No candidate meets acceptance requirements. Older year generated zero executed replacement plans; equal preservation metrics are baseline only. Primary replacement market outcomes were 5/5 or 6/6 losses. Separate competition-only pilot compete39.py reproduces #37 exactly and schedules one pending replacement, no completed trade improvement. Primary only, no promotion. The experiment is not a proof against contextual re-evaluation; it rejects these particular trigger/entry/exit rules.

## Global context monitor and research gaps

context39.py is read-only. Uses existing range recognition (no rebuild), picks sole enclosing parent if unambiguous and avoids deleting based on wick alone. Alternative incomparable ranges remain unresolved. It preserves mother candle across nested IB; full wick containment required. A one-sided wick sweep with range reclaim is a different observation; both edges ambiguous. Uses existing alternation chronology; expected next edge opposite last reaction, near-edge POI can register visit without exact sweep. Near-zone entry remains experimental; no new profitable entry generation or range fix proven by #39. Main's existing IB/deviation logic remains unchanged. Context reports per-TF range position, confirmed swing liquidity, POI, trend and momentum. Missing visit history remains unknown. Actual full range approval across every timeframe remains unvalidated.

forensics39.py: 31 closed primary orders, H4 compression (median last six ranges / median preceding 18 <= .75) 9 trades, 6 wins, +11.92R. Expansion ratio >=1.25, 10 trades, 3 wins, +2.08R. H4 directional efficiency >=.65 had four losses; <=.25 nine trades, five wins, +12.39R. Small, retrospective groups, no causal evidence of direction or validated filter. Absorption requires matched reliable volume delta/CVD and price response; historical OHLC lacks those, no absorption assertion. Compression can precede either direction; label without prediction. Untested stronger variants and changes to range recognition need an independent prospective observation period and fresh pre-registered test.

## Claude integration contract — staged only

1. Recalculate context upon every verified M5 close plus H1/H4/D1/W1 closes and relevant POI, FTA, liquidity and invalidation events. Compare original snapshot to current. Keep W1/D1/H4/H1 trend/range separate, one principal validated range per TF with ambiguous state. M15 and M5 shifts refine execution, not global bias.
2. Keep the existing journal immutable. Old signal id, revision id, as-of close, reason, old and new POI and the evidence sequence. If original target or stop is reached before entry or existing pending rule invalidates the plan, cancel it; no fill can be fabricated. If a valid global thesis changes, mark old plan stale and generate a separately validated hypothesis, never reverse automatically. If original remains valid, preserve the plan during observation until replacement proved.
3. For any signal revision require fresh context, fresh POI/shift, structural SL, unconsumed TP and net RR. Market and Limit separate. Do not shift stop on active trade or move the target to improve reported RR. Risk cap remains unchanged. Distinct outcomes for canceled, unfilled, filled and ambiguous.
4. Proposed Telegram notification only after a material state change, e.g. original plan valid / re-evaluation underway / new plan confirmed / canceled. No duplicate signals, no live trading. Keep separate shadow journals and compare including missed incumbent wins. This contract does not install or activate anything.
5. Acceptance: paired main and distinct annual periods plus prospectively frozen data, >=130 closed valid annual deals, improved PnL, WR, PF and no increase in drawdown. Need intraday range/POI coverage and actual OF data to validate absorption. No model meets all criteria. Main unchanged. Research outcome is reject deployment of #39 automatic replacement.

