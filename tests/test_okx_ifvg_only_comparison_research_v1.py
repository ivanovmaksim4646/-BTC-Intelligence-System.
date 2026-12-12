import unittest
from unittest.mock import patch
from src.okx_ifvg_only_comparison_research_v1 import ifvg_gate

class FilterTests(unittest.TestCase):
    def test_only_ifvg_before_ranking(self):
        plans=[{"poi_kind":"OB"},{"poi_kind":"IFVG","origin_pois":[{"kind":"OB"}]},{"poi_kind":"FVG"}]
        gate={"structural_research":plans,"diagnostics":{"x":1}}
        with patch("src.okx_ifvg_only_comparison_research_v1.ORIGINAL",return_value={"decision":"LONG"}) as original:
            self.assertEqual(ifvg_gate({},gate,None)["decision"],"LONG")
            passed=original.call_args.args[1]
            self.assertEqual(passed["structural_research"],[plans[1]])
            self.assertEqual(passed["diagnostics"],gate["diagnostics"])
            self.assertEqual(len(gate["structural_research"]),3)
    def test_empty_filter_does_not_invent_signal(self):
        with patch("src.okx_ifvg_only_comparison_research_v1.ORIGINAL",return_value={"decision":"NO_TRADE"}) as original:
            self.assertEqual(ifvg_gate({},{"structural_research":[{"poi_kind":"FVG"}]},None)["decision"],"NO_TRADE")
            self.assertEqual(original.call_args.args[1]["structural_research"],[])
if __name__=="__main__":unittest.main()
