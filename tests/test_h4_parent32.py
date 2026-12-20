"""Run from repository root without the large history26.json fixture."""
import ast
import unittest
from pathlib import Path

source = Path(__file__).resolve().parents[1] / 'dev30.py'
module = ast.parse(source.read_text())
module.body = [f for f in module.body if isinstance(f, ast.FunctionDef)
               and f.name in ('nested_h4', 'range_check')]
exec(compile(module, str(source), 'exec'))


def box(low, high):
    return dict(low=low, high=high, mid=(low+high)/2, first_opposite=0, confirmed_at=2)


class H4(unittest.TestCase):
    def setUp(self):
        self.boxes = [box(40832.87,51100.24), box(42507,51100.24), box(42507,48745.12)]
        self.rows = [dict(t=i,l=c-100,h=c+100,c=c) for i,c in enumerate([44000,48000,45000,47000])]

    def eligible(self, price):
        return [b for b in self.boxes if not b['low'] <= price <= b['high']
                and not nested_h4(b, self.boxes[::-1], self.rows, 1, 4)]

    def test_internal(self):
        for price in (49000,42000,51100.24,40832.87):
            self.assertEqual(self.eligible(price), [])

    def test_external(self):
        for price in (51200,40800):
            self.assertEqual(self.eligible(price), self.boxes[:1])

    def test_invalidated(self):
        for row in self.rows[2:]:
            row.update(l=52000,h=53000,c=52500)
        self.assertFalse(nested_h4(self.boxes[1], self.boxes, self.rows, 1, 4))

    def test_unavailable(self):
        for parent in (dict(self.boxes[0],confirmed_at=5),box(40500,50000),self.boxes[1]):
            self.assertFalse(nested_h4(self.boxes[1], [parent], self.rows, 1, 4))
        self.assertFalse(nested_h4(self.boxes[1], self.boxes, self.rows[1:], 1, 4))

    def test_wick_and_future(self):
        self.rows[2]['l']=39000
        self.rows.extend(dict(t=i,l=52000,h=53000,c=52500) for i in (4,5))
        self.assertEqual(self.eligible(49000), [])


if __name__ == '__main__':
    unittest.main()
