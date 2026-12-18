import unittest
from src.okx_deviation_entry_audit import apply_fta
class Fta(unittest.TestCase):
    def check(self,inside,limit,at=900):
        row=dict(shift_close=900,blocking_fta_observed=limit,reasons=[],geometry_status="watch_only")
        apply_fta(row,dict(at=at,opposing={"1h":dict(inside=inside,available_at=0)}))
        return row
    def test_shift(self):
        self.assertEqual(self.check(True,False)["reasons"],["shift_inside_fta"])
    def test_limit(self):
        self.assertEqual(self.check(False,True)["reasons"],["limit_inside_fta"])
    def test_later_snapshot(self):
        self.assertEqual(self.check(True,False,1800)["reasons"],["shift_fta_unknown"])
    def test_clear(self):
        self.assertEqual(self.check(False,False)["geometry_status"],"watch_only")
