import unittest
from src.okx_tda23_inside_context import aggregate, patterns, state, Mother, Context


def bar(t, l, h, c, o=None):
    return dict(t=t, l=l, h=h, c=c, o=c if o is None else o)


class InsideContextTests(unittest.TestCase):
    def test_mother_not_inside_and_nested(self):
        bars = [bar(0, 90, 110, 100), bar(14400, 95, 105, 101),
                bar(28800, 96, 104, 100)]
        self.assertEqual(patterns(bars, 14400), [Mother(90, 110, 28800, 0)])

    def test_sweep_and_reclaim(self):
        p = Mother(90, 110, 28800, 0)
        self.assertEqual(state(p, [bar(28800, 92, 108, 100)]),
                         ("unswept", None, None))
        self.assertEqual(state(p, [bar(28800, 88, 104, 89)]),
                         ("outside", "long", 28800))
        self.assertEqual(state(p, [bar(28800, 88, 104, 89), bar(29700, 89, 103, 99)]),
                         ("reclaimed", "long", 28800))
        self.assertEqual(state(p, [bar(28800, 95, 112, 100)]),
                         ("reclaimed", "short", 28800))

    def test_two_edges_not_ordered(self):
        self.assertEqual(state(Mother(90, 110, 28800, 0), [bar(28800, 89, 111, 100)])[0],
                         "resolved_both_edges")

    def test_incomplete_day_excluded(self):
        bars = [bar(i * 14400, 90, 110, 100) for i in range(6)]
        self.assertEqual(len(aggregate(bars, 86400)), 1)
        self.assertEqual(aggregate(bars[:-1], 86400), [])

    def test_context_causality_and_direction(self):
        h4 = [bar(0, 90, 110, 100), bar(14400, 95, 105, 101)]
        m15 = [bar(28800, 92, 108, 100), bar(29700, 88, 104, 100),
               bar(30600, 95, 111, 101)]
        ctx = Context(h4, m15)
        q = dict(touch_at=28800, direction="long")
        reasons, e = ctx.evaluate(q, 29700, 100)
        self.assertIn("4h_inside_mother_before_sweep", reasons)
        self.assertEqual(e["4h"]["state"], "unswept")
        q["touch_at"] = 29700
        self.assertEqual(ctx.evaluate(q, 30600, 100)[0], [])
        self.assertIn("4h_opposite_sweep_context", ctx.evaluate({**q, "direction":"short"}, 30600, 100)[0])
        self.assertEqual(ctx.evaluate(q, 31500, 100)[1]["4h"]["state"], "resolved_both_edges")

    def test_future_mother_not_visible(self):
        h4 = [bar(0, 90, 110, 100), bar(14400, 95, 105, 101)]
        ctx = Context(h4, [bar(27900, 95, 105, 100)])
        reasons, e = ctx.evaluate(dict(touch_at=27900, direction="long"), 28800, 100)
        self.assertEqual(reasons, [])
        self.assertEqual(e["4h"]["state"], "not_observed")


if __name__ == "__main__":
    unittest.main()
