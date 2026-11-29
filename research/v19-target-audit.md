# V19 — target selection audit (research only)

V14 is the frozen comparison; V18 sweep experiment is not accepted for production. No new annual replay until journal validation gates are met.

## Evidence
- V14 QM M15: 204 net-RR rejections; 96 have first major liquidity diagnostic net RR >=2; 52 have gross RR >=2 but net RR <2.
- V14 OF M15: 163 net-RR rejections; 69 have first major liquidity diagnostic net RR >=2; 47 have gross RR >=2 but net RR <2.
- These are candidate events, not executed trades or verified missed entries. Categories may overlap.
- `research/runner/risk_profile_replay.py::structural_targets` chooses an unswept opposite session level when available, otherwise nearest external level; FTA is calculated separately only within the chosen target path. Major-level diagnostic is not traded.
- Notion filtered BTC + on-plan: 52 records, 40 with notes/errors, all with date and RR, no explicit entry timestamp in date field. Tags overlap: OF 23, HTF POI + LTF QM 15, MTF POI + LTF shift 20, HTF KEY + LTF shift 5, HTF POI/KEY + QM 3. No private rows or screenshots published here. Journal has examples of both overextended targets and underestimated FTA; some on-plan records also express uncertainty about setup quality.

## Next implementation and acceptance
1. Freeze user rules: structural SL, first-edge limit, M15 confirmation, FVG optional, FTA management, net RR >=2, costs. Preserve fixed IB target and session-pair logic.
2. Keep nearest external as control. Research alternative structural objective only when pre-entry context supports a particular unswept major level; choose without RR or future candles. Never simply skip nearer liquidity to pass RR. If evidence insufficient, retain control or mark ambiguous; preserve FTA as nearest relevant obstacle.
3. Use journal examples with available date, direction, session, setup tags and RR to shortlist candidate setups; never use outcome to select. Date-only records with multiple plausible matches or missing exact levels remain unverified. Track unique match, ambiguous, missed, unverifiable separately. Do not label journal data as visually verified.
4. Test mirrored LONG/SHORT, nearer FTA with farther justified TP, no justified major target, swept/invalid levels, fixed IB/session targets unchanged, and RR below 2 after costs. Run short replay before annual; compare held-out period independently. No promotion without evidence.

Status: audit documented; target algorithm and control tests not yet implemented; no V19 replay started.
