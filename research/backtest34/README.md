# #34: verified strong modules + corrected range market execution
Annual OKX BTC-USDT-SWAP, 2025-12-10 through 2026-12-09 UTC; identical OHLC hash to #13; same one-position rule, $1,000 starting capital, 1% risk and 5x leverage caps, 14bps round-trip costs, M15 continuation trailing. No funding or historical OF. Closed-equity drawdown, ambiguous entry bars excluded from PnL. Historical research only; no main changes.

Controls and comparison:
| variant | orders | closed | wins | WR | PnL | PF | DD |
|---|---:|---:|---:|---:|---:|---:|---:|
| #32 paired control |97|34|19|55.88%|27.97%|2.807|5.10%|
| IFVG + session + KEY, no deviation |93|32|19|59.38%|29.33%|3.066|5.10%|
| #34 market deviation instead of limit |98|37|19|51.35%|23.96%|2.278|6.05%|
| #34 hybrid: market when eligible at decision, else limit |99|37|19|51.35%|23.96%|2.278|6.05%|

Range-market only: 8 plans across 7 decision times (H1 6, H4 1, W1 1; counts of plans, not trades). One had no local limit zone. 5 actual simulated closed trades, all negative; two market admissions blocked by known FTA at executable open. Isolated range-market portfolio -4.15%, no wins. Range-limit only: 6 orders, 3 closed, one win, +2.29%; standalone portfolio and combined portfolio differ due to occupancy. No claim that any market route should be deployed. #32 has two additional losses relative to same core. #33 added six losses, omitted. Context and no-sweep near-edge route not declared fully learned.

Reproduction:
1. Use #33 verified historical inputs and commands from the previous research workflow: verified_history, rec28, plans28, dev28 and scan30. Local run used the prior scan29 base stream rewrapped in scan30 format; scan30 alternatives are not used in this experiment. Exact #32 control 97 orders/34 closed/19 wins and PnL 27.97064270141081 was reproduced before interpreting #34.
2. Run `python tests/test_h4_parent32.py` and `python test_market34.py`. Local suite: 41 previous unit tests plus 4 new test methods passed. 
3. `python dev34.py`; `python dev34.py --weekly`; `python study34.py`. The two scans produce the unchanged limit candidates and an additional market stream without a local-entry-zone prerequisite. Market fills at the first M5 open following the 120s latency, no high/low from that fill bar used for admission; recheck geometry, known FTA, RR, and latency invalidation. The no-zone admission is still subject to the same external sweep/Shift/alternation/parent range selection.
4. See summary.json and market/limit outcomes. This was an in-sample paired experiment, NOT an independent validation; no automatic production changes.
