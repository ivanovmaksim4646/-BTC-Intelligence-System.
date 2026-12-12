"""Research-only width eligibility; risk geometry and production files unchanged."""
from decimal import Decimal
from src.okx_m15_structural_gate import prior_poi_zones as original

MIN_USD={900:Decimal("30"),3600:Decimal("100")}

def allowed(zone,step):
    minimum=MIN_USD.get(step)
    if minimum is None or zone.get("kind") not in ("FVG","IFVG"):return True
    # OKX quote decimals: exact inclusive boundary, not binary float subtraction.
    return Decimal(str(zone["high"]))-Decimal(str(zone["low"]))>=minimum

def prior_poi_zones(bars,step,head,direction):
    return [z for z in original(bars,step,head,direction) if allowed(z,step)]
