# Research #40 — recovery of combined #36
2026-12-31. Research only; production Claude and main untouched.

## Reproducibility
Recovered frozen #36 proposals from artifact 17436701772, historical OHLC from 17210004629, #37 from 17437889534 and older #38 proposals from 17439562551. Archived SHA-256 verified. Reproduced #36 order count, closed count, wins, losses, BE, PnL, PF, DD to tolerance 1e-8. 18 unit tests passed (12 original, 6 new). The primary window is 365 days ending 2026-12-10 UTC. Source: primary-summary.json and study40.py. Replay assumes 1% risk, 5x cap, 14bps round-trip costs, excludes funding; ambiguous OHLC execution censored; DD based on closed equity, not intratrade equity.

## Root cause and correction
plans28 calculated ib_veto but study36 admission ignored it. 101 closed trades with recorded IB conflicts, 12 wins / 89 losses, -50.82443R. Honors explicit flags in diagnostic; missing assessment is allowed by that diagnostic only. This identifies internal logic inconsistency, not independent proof of correct Inside Bar labels. Permissive RB/Breaker contextual candidates competed with the core as independent entry models. New research role stream uses frozen structural core plus contextual extras requiring explicit no-IB-conflict, active aligned HTF POI, fresh key sweep or Inside Bar tag, confirmed M15 QM and IFVG entry. Same-head competing extra suppressed when core already exists. Range proposals only observe; no validated new range detector. No change to core entry/SL/TP; occupancy may still displace trades. Full comparisons track added and displaced fills. No fresh user-labeled chart recognition test performed.

## Primary results
| Variant | Closed | PnL % | PF | Closed DD % |
|---|---:|---:|---:|---:|
| Original #36 | 152 | -32.143 | 0.693 | 37.706 |
| #36 honor existing IB veto | 63 | 6.168 | 1.134 | 8.362 |
| Structural core fixed | 58 | 8.317 | 1.197 | 9.278 |
| Role combination fixed | 59 | 7.234 | 1.168 | 9.278 |
| Core BE | 59 | 13.615 | 1.384 | 6.978 |
| Role combination BE | 61 | 12.229 | 1.335 | 6.978 |
| Core structural trailing | 60 | 19.065 | 1.565 | 6.745 |
| Role combination trailing | 61 | 18.516 | 1.540 | 6.745 |

All role extras variants underperform their paired core; only two extra context fills closed, no wins. Do not promote role extras, do not claim 130 trades/year or validated complete user strategy. Frozen core is not identical to production Claude nor #37. Independently validate on older 2022-10–2023-10 window using checksummed source data, same code and rules (workflow run 52982287353). No tuning to older results. Need user-example recognition verification before widening Inside Bar or deviation trading; further missed-entry diagnosis must discriminate candidate quality, missed limits and strategy occupancy. Preserve existing production policy until independent evidence establishes value.
