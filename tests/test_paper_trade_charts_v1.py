import unittest
from src.paper_trade_charts_v1 import select_bars, levels, outcome_cutoff

class EvidenceTests(unittest.TestCase):
    def test_no_future_and_m15_aggregation(self):
        base=1800000000
        bars=[dict(t=base+i*300,o=100+i,h=102+i,l=99+i,c=101+i) for i in range(60)]
        out=select_bars(bars,base+48*300+100,900)
        self.assertEqual(out[-1]["t"]+900,base+48*300)
        self.assertEqual(out[-1]["o"],145)
        self.assertEqual(out[-1]["h"],149)
        self.assertEqual(out[-1]["c"],148)
    def test_gap_fails(self):
        base=1800000000
        bars=[dict(t=base+i*300,o=100,h=102,l=99,c=101) for i in range(60) if i!=58]
        with self.assertRaises(ValueError):
            select_bars(bars,base+60*300,300)
    def test_no_post_signal_levels(self):
        row=dict(entry=100,stop_loss=90,take_profit=120,active_stop_loss=100,exit_price=120)
        self.assertEqual([x[0] for x in levels(row,"signal")],["Entry","SL","TP"])
        self.assertEqual(outcome_cutoff(dict(status="win",closed_at=1800000000)),(1800000000,"closed_at"))

    def test_render_png(self):
        import tempfile
        from pathlib import Path
        from src.paper_trade_charts_v1 import render
        base=1800000000
        bars=[dict(t=base+i*300,o=100+i,h=102+i,l=99+i,c=101+i) for i in range(60)]
        row=dict(id="a"*24,direction="long",entry=150,stop_loss=145,take_profit=165,shift_close_utc=base+45*300)
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"chart.png"
            render(row,bars,base+60*300,"signal",path)
            self.assertTrue(path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
