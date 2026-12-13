# Strategy cross-check against the owner's journal (2026-12-13)

Sources: existing course specification docs/TDA_COURSE_V18.md on research/tda-v18-course; Notion trading journal, 66 records explicitly marked По плану, all instruments (complete filtered query). Tags overlap and are not independent trades or expert swing-coordinate labels.

## Findings
- 36 records tagged M15 Shift; 14 M5 Shift; 18 H1 Shift; 1 H4 Shift. M15 is the default, not a universal mandatory timeframe across every model. H1 and M5 need separate routes.
- 24 MTF POI + LTF shift, 17 HTF POI + LTF QM, 6 HTF KEY + LTF shift, 5 HTF POI/KEY + QM, 3 deviation/liquidity/shift, 26 OF. Multiple tags per record.
- M15 FVG 13, M15 IFVG 7, M15 OB 4, M15 RB 1: local entry models must be separated from the Shift confirmation. Counts alone do not prove an entry type.
- H4 RB appears in 8 records, yet implementation lacks full RB route. Range deviation and KEY routes also need independent coverage.

## Specific owner annotations (paraphrased; no outcome-based labels)
- BTC #23, 2025-01-13: range deviation, external liquidity removal, M15 Shift. Reviewed M15 image shows local high around 91.75k preceding the deep sweep around 89.02k, followed by upward break. Price estimates from chart, not machine labels.
- BTC #60, 2026-11-03: owner doubts M5 Shift, despite plan checkbox. Reviewed M15 chart cannot validate M5 anchor; keep uncertain, not negative ground truth.
- BTC #29: explicit M5 Shift with H1 FVG; FTA and missing HTF context recorded as problems. A Shift can exist while overall setup is invalid.
- BTC #46: external liquidity, H1 Shift, nearest H1 FVG retest; do not require M15 confirmation for this separately labeled route.
- BTC #47 (2026-10-13): owner prefers H4 OB over H1 FVG as origin; M15 Shift. Distinguish senior origin from local execution zone.
- BTC #31: M15 Shift alone insufficient when EQL remain, reaction weak and FTA overhead; owner expresses uncertainty. Preserve context rather than global fixed veto.

## Engineering implications
Implement nearest opposite swing relative to reaction extreme, distinguish swing recognition from admission and direct entry from retest. Do not infer a QM shoulder sweep as a universal Shift requirement. Do not derive fixed pivot width or FTA distance from tag counts. Build a source-linked labeled dataset; exact timestamps and levels need chart/candle alignment and independent review. Only two LTF images reviewed in this pass; not a full 66-image review. No production changes or annual backtest.
