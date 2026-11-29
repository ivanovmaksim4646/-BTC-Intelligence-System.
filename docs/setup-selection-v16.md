# Setup selection contract — V16 research

1. Context first: closed HTF D1/W1/MN structure, H4/H1 POI or relevant liquidity. Distinguish correction from continuation. Sessions are context, not arbitrary quotas.
2. Use a confirmed M15 local reversal after interaction with POI or liquidity. A local pivot is not external BOS. QM requires swept shoulder; continuation can use a valid POI reaction without mandatory sweep. M5 is auxiliary.
3. Choose a fresh entry zone from the confirmed reaction leg, proximal edge. FVG is optional; a valid OB/IFVG is allowed. No market chase after displacement. A later-formed zone cannot be used retroactively.
4. SL behind the actual invalidation. TP meaningful untouched opposing liquidity; FTA is separate. Compute net RR only after structural selection. Research minimum 1:1, no moving SL or skipping TP just to meet RR.
5. Keep pending, missed, cancelled, filled and closed outcomes separate. No hindsight entries; next-bar execution, ambiguity policy, fees/slippage/funding, 1% risk and 5x cap as before.
6. V16 adds an independent M15-only contextual variant, retaining all original V15 controls. Experimental one-right pivot fallback and fresh last-opposite-candle OB fallback. No user-journal match, no live deployment, no claim of profitability. Binance OHLC/taker-volume proxy only. Actual journal example validation and full flow remain necessary.
