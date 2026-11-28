import datetime as dt
import unittest
from src.advisory_completion_v2 import cvd,bls_actual,ledger,forecast_value
class CompletionTests(unittest.TestCase):
    def setUp(self):self.now=dt.datetime(2026,11,28,16,tzinfo=dt.timezone.utc)
    def test_cvd_gap(self):
        end=int(self.now.timestamp()*1000)
        raw=dict(db=True,base="BTC",type="spot",step=300000,t=[end-900000,end-300000],net=[1,2],v=[10,12])
        a=cvd(raw,"spot",self.now)
        self.assertEqual(a["windows"]["M5"]["net_direction"],"LONG")
        self.assertNotIn("M15",a["windows"])
        self.assertEqual(cvd(raw,"perp",self.now)["status"],"unavailable")
    def test_bls_cpi(self):
        event=dict(category="CPI",release_at_utc="2026-11-10T13:30:00+00:00")
        html="<p>Tuesday, November 10, 2026</p><p>CONSUMER PRICE INDEX - OCTOBER 2026</p><table><tr><td>All items</td><td>0.6</td><td>0.5</td><td>-0.4</td><td>0.1</td><td>0.4</td><td>0.6</td><td>0.4</td><td>-</td></tr></table>"
        a=bls_actual(html,event,self.now)
        self.assertEqual(a["CPI m/m"]["value"],.4)
        self.assertEqual(a["CPI m/m"]["previous_official"],.6)
        self.assertNotIn("CPI y/y",a)
        self.assertEqual(bls_actual(html.replace("November 10","November 9"),event,self.now),{})
    def test_bls_employment(self):
        event=dict(category="NFP_UNEMPLOYMENT",release_at_utc="2026-11-06T13:30:00+00:00")
        html="<p>Friday, November 6, 2026</p><p>THE EMPLOYMENT SITUATION - OCTOBER 2026</p><p>Total nonfarm payroll employment fell by 165,000 in October, and the unemployment rate changed little at 4.1 percent.</p>"
        a=bls_actual(html,event,self.now)
        self.assertEqual(a["Non-Farm Employment Change"]["value"],-165)
        self.assertEqual(a["Unemployment Rate"]["value"],4.1)
    def test_ledger(self):
        t=self.now+dt.timedelta(days=1)
        event=dict(category="CPI",release_at_utc=t.isoformat(),classification="official_published_schedule_only")
        f=dict(category="CPI",release_at_utc=t.isoformat(),title="CPI m/m",forecast="0.2%",forecast_observed_at_utc=self.now.isoformat())
        a=ledger([], [event],[f],self.now)
        self.assertEqual(a[0]["forecasts"]["CPI m/m"]["forecast"],"0.2%")
        self.assertEqual(ledger(a,[],[],t)[0]["forecasts"],a[0]["forecasts"])
        self.assertEqual(forecast_value("165K","thousand_jobs"),165)
        self.assertIsNone(forecast_value("165%","thousand_jobs"))
