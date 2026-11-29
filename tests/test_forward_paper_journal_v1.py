import unittest,datetime as dt
from src.forward_paper_journal_v1 import admit,advance,stats,VENUE
NOW=dt.datetime(2026,11,26,12,tzinfo=dt.timezone.utc)
def preview():
    return {"source":VENUE,"classification":"paper_signal_preview_only","execution_enabled":False,"generated_at_utc":NOW.isoformat(),"decision":"LONG","paper_signal":{"direction":"long","paper_only":True,"entry":100,"stop_loss":99,"take_profit":104,"cost_bps":14,"entry_close_utc":int(NOW.timestamp())}}
class Tests(unittest.TestCase):
    def test_disabled(self):self.assertIsNone(admit(preview(),[],NOW))
    def test_risk_and_duplicate(self):
        r=admit(preview(),[],NOW,True)
        self.assertLessEqual(r["risk_usd"],10.000001)
        self.assertGreater(r["eligible_from"],NOW.timestamp())
        self.assertIsNone(admit(preview(),[r],NOW,True))
    def test_win(self):
        r=admit(preview(),[],NOW,True);t=r["eligible_from"]
        bars=[{"t":t,"o":100,"h":101,"l":99.5,"c":100},{"t":t+300,"o":100,"h":104,"l":100,"c":104}]
        result=advance(r,bars,NOW+dt.timedelta(minutes=15))
        self.assertEqual(result["status"],"win")
        self.assertGreater(result["r_multiple"],2)
        self.assertEqual(stats([result])["win_rate_pct"],100)
    def test_ambiguous(self):
        r=admit(preview(),[],NOW,True);t=r["eligible_from"]
        result=advance(r,[{"t":t,"o":100,"h":104,"l":99,"c":100}],NOW+dt.timedelta(minutes=10))
        self.assertEqual(result["status"],"censored_entry_bar")
        self.assertIsNone(stats([result])["win_rate_pct"])

    def managed(self,direction="long"):
        p=preview()
        p["decision"]=direction.upper()
        p["paper_signal"].update(direction=direction,management="fta_or_ltf_shift_be_v1",fta=101 if direction=="long" else 99,episode_id="test-episode")
        if direction=="short":p["paper_signal"].update(stop_loss=101,take_profit=96)
        return p
    def test_fta_alone_does_not_move_stop(self):
        r=admit(self.managed(),[],NOW,True);t=r["eligible_from"]
        bars=[{"t":t,"o":100,"h":100.5,"l":99.5,"c":100.2},
              {"t":t+300,"o":100.2,"h":101.2,"l":99.8,"c":100.5}]
        active=advance(r,bars,NOW+dt.timedelta(minutes=15))
        self.assertEqual(active["active_stop_loss"],99)
        self.assertEqual(active["post_entry_fta_bar"],t+300)
        self.assertIsNone(active["be_trigger"])
    def test_fta_then_opposing_m15_moves_stop_next_bar(self):
        from unittest.mock import patch
        r=admit(self.managed(),[],NOW,True);t=r["eligible_from"]
        bars=[{"t":t,"o":100,"h":100.5,"l":99.5,"c":100.2},
              {"t":t+300,"o":100.2,"h":101.2,"l":99.8,"c":100.5},
              {"t":t+600,"o":100.5,"h":100.8,"l":99.9,"c":100}]
        with patch("src.forward_paper_journal_v1.opposing_shift",return_value=True):
            active=advance(r,bars[:2],NOW+dt.timedelta(minutes=15))
        self.assertEqual(active["active_stop_loss"],100)
        self.assertEqual(active["be_trigger"],"opposing_m15_shift_after_fta")
        self.assertEqual(active["be_effective_from"],t+600)
        result=advance(active,bars,NOW+dt.timedelta(minutes=20))
        self.assertEqual(result["status"],"be")
        self.assertLess(result["pnl_usd"],0)
        self.assertEqual(stats([result])["be"],1)
    def test_pre_fill_fta_retains_both_directions(self):
        for d in ("long","short"):
            r=admit(self.managed(d),[],NOW,True);t=r["eligible_from"]
            b={"t":t,"o":100.5,"h":101.2,"l":100.4,"c":101} if d=="long" else {"t":t,"o":99.5,"h":99.6,"l":98.8,"c":99}
            active=advance(r,[b],NOW+dt.timedelta(minutes=10))
            self.assertEqual(active["status"],"pending")
            self.assertEqual(active["pre_entry_fta_bar"],t)
            fill={"t":t+300,"o":100,"h":100.5,"l":99.5,"c":100}
            active=advance(active,[b,fill],NOW+dt.timedelta(minutes=15))
            self.assertEqual(active["status"],"open")
            self.assertNotIn("post_entry_fta_bar",active)
    def test_target_before_fill_cancels_both_directions(self):
        for d in ("long","short"):
            r=admit(self.managed(d),[],NOW,True);t=r["eligible_from"]
            b={"t":t,"o":101,"h":104.2,"l":100.5,"c":104} if d=="long" else {"t":t,"o":99,"h":99.5,"l":95.8,"c":96}
            result=advance(r,[b],NOW+dt.timedelta(minutes=10))
            self.assertEqual(result["status"],"cancelled")
            self.assertEqual(result["cancel_reason"],"target_before_entry")
    def test_same_bar_entry_and_fta_not_censored(self):
        r=admit(self.managed(),[],NOW,True);t=r["eligible_from"]
        result=advance(r,[{"t":t,"o":100,"h":101.2,"l":99.5,"c":101}],NOW+dt.timedelta(minutes=10))
        self.assertEqual(result["status"],"open")
        self.assertNotIn("post_entry_fta_bar",result)
    def test_fta_cannot_retroactively_prevent_original_stop(self):
        r=admit(self.managed(),[],NOW,True);t=r["eligible_from"]
        bars=[{"t":t,"o":100,"h":100.5,"l":99.5,"c":100},
              {"t":t+300,"o":100,"h":101.2,"l":98.9,"c":100.5}]
        result=advance(r,bars,NOW+dt.timedelta(minutes=15))
        self.assertEqual(result["status"],"loss")
        self.assertEqual(result["exit_price"],99)
    def test_episode_duplicate_after_terminal_status(self):
        r=admit(self.managed(),[],NOW,True)
        r["status"]="cancelled"
        self.assertIsNone(admit(self.managed(),[r],NOW,True))
    def test_shift_before_fta_cannot_move_stop(self):
        from unittest.mock import patch
        r=admit(self.managed(),[],NOW,True);t=r["eligible_from"]
        bars=[{"t":t,"o":100,"h":100.5,"l":99.5,"c":100.1},
              {"t":t+300,"o":100.1,"h":100.8,"l":100.05,"c":100.7}]
        with patch("src.forward_paper_journal_v1.opposing_shift",return_value=True):
            result=advance(r,bars,NOW+dt.timedelta(minutes=15))
        self.assertIsNone(result["be_trigger"])
        self.assertEqual(result["active_stop_loss"],99)
    def test_m5_only_near_fta(self):
        from unittest.mock import patch
        for distance in (.4,1):
            p=self.managed();p["paper_signal"]["fta"]=100+distance
            r=admit(p,[],NOW,True);t=r["eligible_from"]
            bars=[{"t":t,"o":100,"h":100.2,"l":99.5,"c":100.1},
                  {"t":t+300,"o":100.1,"h":101.2,"l":100.05,"c":100.2}]
            with patch("src.forward_paper_journal_v1.opposing_shift",side_effect=lambda b,i,f,d,tf:tf=="5m"):
                result=advance(r,bars,NOW+dt.timedelta(minutes=15))
            self.assertEqual(result["active_stop_loss"],100 if distance<=.5 else 99)


    def test_unfilled_pending_not_a_win(self):
        p=preview()
        p["paper_signal"].update(model="SESSION_SWEEP_M15_SHIFT",entry_mode="pending_limit_at_confirmed_shift",poi_kind="OB")
        r=admit(p,[],NOW,True)
        self.assertEqual(r["model"],"SESSION_SWEEP_M15_SHIFT")
        t=r["eligible_from"]
        outcome=advance(r,[{"t":t,"o":101,"h":105,"l":100.5,"c":104}],NOW+dt.timedelta(minutes=10))
        self.assertEqual(outcome["status"],"cancelled")
        self.assertEqual(outcome["cancel_reason"],"target_before_entry")
        result=stats([outcome])
        self.assertEqual(result["unfilled"],1)
        self.assertEqual(result["wins"],0)
        self.assertEqual(result["losses"],0)
        self.assertIsNone(result["win_rate_pct"])

    def test_pending_survives_old_timer_and_fills_later(self):
        for direction in ("long","short"):
            r=admit(self.managed(direction),[],NOW,True);t=r["eligible_from"]
            self.assertNotIn("expires_at",r)
            self.assertEqual(r["pending_policy"],"structure_v1")
            b={"o":100.6,"h":100.8,"l":100.4,"c":100.6} if direction=="long" else {"o":99.4,"h":99.6,"l":99.2,"c":99.4}
            bars=[dict(b,t=t+i*300) for i in range(12)]
            pending=advance(r,bars,NOW+dt.timedelta(minutes=65))
            self.assertEqual(pending["status"],"pending")
            fill={"t":t+3600,"o":100,"h":100.4,"l":99.6,"c":100}
            self.assertEqual(advance(pending,bars+[fill],NOW+dt.timedelta(minutes=70))["status"],"open")

    def test_opposing_shift_after_pre_entry_fta_cancels(self):
        from unittest.mock import patch
        for direction in ("long","short"):
            p=self.managed(direction)
            r=admit(p,[],NOW,True);t=r["eligible_from"]
            b={"o":101,"h":101.2,"l":100.5,"c":101} if direction=="long" else {"o":99,"h":99.5,"l":98.8,"c":99}
            bars=[dict(b,t=t+i*300) for i in range(2)]
            with patch("src.forward_paper_journal_v1.opposing_shift",return_value=True):
                result=advance(r,bars,NOW+dt.timedelta(minutes=15))
            self.assertEqual(result["status"],"cancelled")
            self.assertEqual(result["cancel_reason"],"opposing_15m_shift_after_pre_entry_fta")
            self.assertEqual(stats([result])["unfilled"],1)
