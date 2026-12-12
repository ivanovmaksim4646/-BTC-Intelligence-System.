# TDA v18 — course reference and implementation contract

Source: user-supplied IMG_5901–IMG_5941 (46 uploads, 41 unique by SHA-256). The screenshots are not redistributed here; identifiers are retained for checking. This document separates course statements, user trading rules and engineering hypotheses.

## Course
- IMG_5901–5910: HTF provides context/phase/BIAS/liquidity; no direct entry. MTF develops the scenario and working POI/key level. LTF confirms and executes that scenario. Work top-down.
- IMG_5911–5915: BTC high-liquidity intraday default D1→H4→M15; W1/D1, H4/H1, M15/M5 are intraday period groupings.
- IMG_5915–5918: POI = FVG, OB, RB; Key Level = external/internal BSL/SSL, PWH/PWL, PDH/PDL. A zone's role depends on period. Three-period context→main zone→entry, or two-period main zone→entry. Senior POI is not the entry model.
- IMG_5919–5924: EURUSD example demonstrates refining an H1 OB to M5 entry for intraday, not a universal BTC M5 requirement.
- IMG_5925–5927: Market Shift is the break of the nearest opposite swing relative to the extreme testing POI/Key Level. It is not a global BOS and need not be a QM with a swept shoulder. Shift can itself be an entry model; an LTF OB/FVG/RB alone is less reliable.
- IMG_5928–5936: FTA is the nearest opposing FVG/OB/RB on the subordinate period, not automatically the nearest liquidity or the final TP. Evaluate it before entry; reaction may threaten the original idea, and invalidation can permit a fresh setup. Session timing matters in the example.
- IMG_5937–5941: ordered workflow: HTF context, MTF confirmation (if three-period), FTA evaluation, LTF entry model, manage risk. If no MTF Shift, reassess/wait rather than force a three-period entry. Two-period route remains valid.

## User's BTC-specific rules (not necessarily stated by the course)
- M15 primary confirmation, M5 only optional separate research from H1 POI toward local liquidity; not a baseline veto or trusted standalone confirmation. Example RR 1:3 (confirm transcription before hard-coding); baseline net RR ≥2.
- After H1/H4 POI test, M15 Shift is sufficient structural confirmation; M15 FVG/IFVG/OB/RB retest is one possible entry variant, not compulsory. Compare direct Shift entry separately; never assume fills.
- Fibonacci range: last impulse extreme to first opposite swing, 0/0.5/1, midpoint reaction confirms range; no entry from 0.5. Freeze boundaries after confirmation. Separate H4/D1/W1 Inside Bar range only ahead of or after major liquidity. Deviation outside range then return with M15 or H1 Shift; stop beyond deviation extreme, target opposite range edge. Do not cancel on first H4 close outside solely because it is outside.
- Preserve #13 structure-trailing exit/fees/risk as control; no discretionary premature closure for research. Course FTA defensive risk reduction is an independent variant, not silently imposed.
- Ordinary FVG: full wick fill removes fresh FVG; body close beyond invalidates, repeated tests must be deeper. Do not assume a fixed maximum number without testing. IFVG separately defined by inversion.

## Implementation and validation
New shared causal primitives are experimental. One-left/right swing definition is an engineering proxy, not supplied by course. No fixed FTA proximity threshold is asserted as course fact. Require timestamped closed candles, explicit source, separate role and reason codes; do not invent RB detection, range reaction or HTF scenario if not supported by inputs. Compare #13 unchanged vs local Shift (no QM mandatory), direct vs local retest, 2-period vs 3-period, FTA before entry, then Fibonacci and Inside Bar separately. Retain rejected/unfilled candidates and render actual candle charts with origin, touch, local swing, shift, FTA, entry, SL, TP. Use identical 365-day window, costs, risk, and management; report count, WR, PF, return, drawdown, per-model statistics and out-of-sample performance. No promotion until tested. No real trades.
