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

    def test_vintage_first_new_period(self):
        from src.advisory_completion_v2 import vintage_csv,vintage_metric
        day=dt.date(2026,11,10)
        before={dt.date(2026,9,1):100,dt.date(2026,8,1):99}
        after=dict(before);after[dt.date(2026,10,1)]=100.4
        spec=("CPI m/m","CPIAUCSL","pct_mom",1)
        a=vintage_metric(before,after,spec,day,"CPI")
        self.assertAlmostEqual(a["value"],.4)
        self.assertFalse(a["first_release_verified"])
        self.assertIsNone(vintage_metric(after,after,spec,day,"CPI"))
        self.assertEqual(vintage_csv("observation_date,CPIAUCSL_20261110\n2026-10-01,100.4\n", "CPIAUCSL",day),{dt.date(2026,10,1):100.4})
        with self.assertRaises(ValueError):vintage_csv("observation_date,CPIAUCSL\n2026-10-01,100.4\n","CPIAUCSL",day)

    def test_documented_grid_decode(self):
        import base64
        from src.advisory_liquidations_v1 import swole
        stamp=int(self.now.timestamp()*1000)
        raw=dict(coin="BTC",price=59000,as_of=stamp,price_as_of=stamp,db=True,error=False,price_stale=False,
                 rows=2,cols=3,model="v1",cap=1000,y0=58000,ratio=1.005,t0=stamp-600000,dt=300000,
                 cells=base64.b64encode(bytes([0,2,3,4,0,255])).decode())
        a=swole(raw,"heatmap",self.now)
        self.assertEqual(a["status"],"provider_grid_decoded")
        self.assertEqual(a["decoded_cells"],6)
        self.assertEqual(a["nonzero_cells"],4)
        raw["cells"]=base64.b64encode(bytes([1])).decode()
        self.assertEqual(swole(raw,"heatmap",self.now)["status"],"invalid_encoded_grid")

    def test_recovery_guard(self):
        from src.advisory_recovery_guard_v1 import refresh_needed,NAMES
        docs={k:dict(classification="advisory_only",generated_at_utc=self.now.isoformat()) for k in NAMES}
        self.assertFalse(refresh_needed("workflow_run",docs,self.now))
        self.assertTrue(refresh_needed("workflow_run",docs,self.now+dt.timedelta(minutes=10)))
        self.assertTrue(refresh_needed("push",docs,self.now))
        del docs["completion"]
        self.assertTrue(refresh_needed("schedule",docs,self.now))

    def test_fomc_official_fraction(self):
        from src.advisory_completion_v2 import fed_statement
        row=dict(category="FOMC",release_at_utc="2026-10-28T18:00:00+00:00")
        a=fed_statement("October 28, 2026 Federal Reserve issues FOMC statement For release at 2:00 p.m. EDT The Committee decided to maintain the target range for the federal funds rate at 3-3/4 to 4 percent.",row,self.now,"official")
        self.assertEqual(a["Federal Funds target upper bound"]["target_lower_pct"],3.75)
        self.assertEqual(a["Federal Funds target upper bound"]["value"],4)
    def test_gdp_official(self):
        from src.advisory_completion_v2 import official_bea_actual
        row=dict(category="GDP",release_at_utc="2026-11-25T13:30:00+00:00")
        a=official_bea_actual("RELEASE AT 8:30 a.m. EST, Wednesday, November 25, 2026 GDP (Second Estimate) and Corporate Profits, 3rd Quarter 2026 Real gross domestic product (GDP) increased at an annual rate of 4.3 percent.",row,self.now,"official")
        self.assertEqual(a["Real GDP q/q annualized"]["value"],4.3)
        self.assertEqual(a["Real GDP q/q annualized"]["estimate_stage"],"second")
