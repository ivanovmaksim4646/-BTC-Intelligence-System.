# Recognition acceptance gate — independent of PnL

Sources: docs/TDA_RESEARCH_V19.md; research/tda22-validation/README.md; course contract on research/tda-v18-course:docs/TDA_COURSE_V18.md.

## Confirmed implementation gaps
- TDA20 shift_at chooses a fixed 1/2-neighbor pivot proxy and searches only 24 M15 bars for touch candidates. Neither limit is a course rule.
- origins uses candle overlap, which alone cannot distinguish first approach, repeated test or ongoing occupancy. Do not reject all occupancy: preserve separate approach/episode evidence.
- TDA22 reaction_status rejects non-extreme candidate touches; it does not itself reconstruct a causal reaction episode or independently establish the correct nearest swing.
- TDA22 replay compares two supplemental retest policies, not direct Shift versus retest; the course permits both.
- RB, full key-level route, NY and range models remain incomplete; IFVG repeat policy and OB origin evidence remain uncertain.
- The 104-trade audit provides OHLC evidence, not independent expert labels. A loss is not a recognition error.

## Acceptance dataset
Reuse 60 control and 44 supplemental audited trades, plus rejected/no-entry examples sampled without outcome information. Freeze decision timestamp and hide future candles/outcomes during labeling. Record event ID, source candle hashes, HTF/MTF/LTF route and evidence, POI type/timeframe/bounds/availability, approach and touch episode, reaction extreme, nearest opposite swing and confirmation time, first body-close Shift, FTA type/timeframe/bounds, direct and retest variants separately, structural SL and target, label valid/invalid/uncertain and reason. Never use the old detector as ground truth. Resolve uncertain labels against original course examples or user journal; do not silently invent missing rules.

## First engineering stage
Implement causal reaction-episode evidence independently of trade admission. Distinguish touch from occupancy, retain deeper extremes and equal retests, verify candidate swing and first close, preserve alternative anchors, log ambiguity. Validate LONG/SHORT mirror cases, gaps, repeated touches, invalidation, missing history and no lookahead. Do not force a fixed pivot proxy as theory. Measure event-level precision/recall only against independent labeled examples; report coverage, abstentions, exact anchor agreement and errors by model. No full-year financial replay until recognition evidence reviewed. Preserve main and #13 unchanged.
