import unittest
from src.ai_learning_engine_v1 import extract, features, report, walk_forward, MIN_TRAIN

def row(i=0, **extra):
    r=dict(id=str(i),paper_only=True,direction="long",model="MTF_POI_QM_M15",
           poi_kind="FVG",issued_at_utc=10000+i*100,closed_at=10050+i*100,
           entry=100,stop_loss=98,take_profit=106,fta=102,status="win",r_multiple=2.8)
    r.update(extra)
    return r

class LearningTest(unittest.TestCase):
    def test_scale_and_outcome_isolation(self):
        a=row()
        b=dict(a,entry=100000,stop_loss=98000,take_profit=106000,fta=102000,
               r_multiple=-1,status="loss",active_stop_loss=99999)
        self.assertEqual(features(a,10000),features(b,10000))
    def test_no_future_context(self):
        r=row(signal_context=dict(asof_utc=10001,context_asof_utc=10000,
                                    factors=[dict(name="OI",status="for")]))
        f,valid=features(r,10000)
        self.assertFalse(valid)
        self.assertEqual(f["factor:OI=missing"],1)
    def test_closed_only_and_no_duplicate(self):
        r=report([row(),row(),row(1,status="cancelled"),row(2,paper_only=False)])
        self.assertEqual(r["labeled_outcomes"],1)
        self.assertEqual(r["unique_experience"],2)
        self.assertFalse(r["promotion_allowed"])
        self.assertEqual(r["model_evaluation"]["status"],"insufficient_independent_samples")
    def test_conflicting_duplicate(self):
        x,rejects=extract([row(),row(r_multiple=-1)])
        self.assertEqual(x,[])
        self.assertEqual(rejects["conflicting_duplicate_id"],1)
    def test_walk_forward_no_future_exits(self):
        rows=[row(i, r_multiple=1. if i%2 else -1.) for i in range(100)]
        rows[0]["closed_at"]=10**9
        exp,_=extract(rows)
        r=walk_forward(exp)
        self.assertEqual(r["status"],"research_evaluated_not_approved")
        self.assertEqual(r["validation_count"],30)
        for x in r["predictions"]:
            self.assertLess(x["latest_training_close"],x["issued"])
            self.assertGreaterEqual(x["training_count"],MIN_TRAIN)
    def test_context_training_excludes_legacy_outcomes(self):
        rows=[row(i) for i in range(100)]
        r=report(rows)
        self.assertEqual(r["labeled_outcomes"],100)
        self.assertEqual(r["context_training_eligible"],0)
        self.assertEqual(r["model_evaluation"]["status"],"insufficient_independent_samples")
        self.assertEqual(r["model_evaluation"]["excluded_missing_context"],100)
        rows=[row(i,signal_context=dict(asof_utc=9999+i*100,
              context_asof_utc=9998+i*100,factors=[dict(name="OI",status="neutral")]))
              for i in range(100)]
        r=report(rows)
        self.assertEqual(r["context_training_eligible"],100)
        self.assertEqual(r["model_evaluation"]["validation_count"],30)
        self.assertFalse(r["promotion_allowed"])
    def test_break_even_net_r_not_zeroed(self):
        self.assertEqual(report([row(status="be",r_multiple=-.2)])["net_r_total"],-.2)

    def test_decision_audit(self):
        a=row(0,status="cancelled",cancel_reason="target_before_entry")
        b=row(1,status="cancelled")
        c=row(2,status="expired")
        d=row(3,status="pending")
        e=row(4,status="win",cancel_reason="target_before_entry")
        result=report([a,b,c,d,e,a])
        audit=result["decision_audit"]
        self.assertEqual(audit["unfilled_total"],3)
        self.assertEqual(audit["recorded_target_before_entry"],1)
        self.assertEqual(audit["unfilled_reasons"],{"cancelled:target_before_entry":1,"cancelled:unknown":1,"expired":1})
        self.assertEqual(audit["pending"],1)
        self.assertIsNone(audit["missed_unissued_candidates"])
        self.assertIsNone(audit["market_counterfactual_r"])
        self.assertEqual(result["labeled_outcomes"],1)
        self.assertEqual(result["net_r_total"],2.8)
        self.assertEqual(features(a,10000),features(dict(a,cancel_reason="different"),10000))

    def test_timestamp_only_or_malformed_context_not_training_evidence(self):
        for factors in (None, {}, [], [dict(name="OI",status="missing")],
                        [dict(name=[],status="for")],
                        [dict(name="OI",status="for"),dict(name="OI",status="against")]):
            r=row(signal_context=dict(asof_utc=9999,context_asof_utc=9998,factors=factors))
            f,valid=features(r,10000)
            self.assertFalse(valid)
            self.assertEqual(f["factor:OI=missing"],1)
            self.assertEqual(report([r])["context_training_eligible"],0)

    def test_cancelled_or_nonfinite_outcomes_never_become_labels(self):
        result=report([row(status="cancelled",r_multiple=10),
                       row(1,r_multiple=float("inf")),row(2,closed_at=10200)])
        self.assertEqual(result["labeled_outcomes"],0)

    def test_independent_geometry_audit(self):
        from src.ai_learning_engine_v1 import signal_geometry_audit
        r=row(shift_close_utc=9999,poi_available_at=9998)
        x=signal_geometry_audit(r,10000)
        self.assertEqual(x["gross_rr"],3)
        self.assertTrue(x["fta_before_tp"])
        self.assertFalse(x["net_rr_verified"])
        self.assertFalse(x["setup_validated"])
        self.assertEqual(x,signal_geometry_audit(dict(r,status="loss",r_multiple=-1,active_stop_loss=105),10000))
        x=signal_geometry_audit(dict(r,take_profit=103,shift_close_utc=10001),10000)
        self.assertIn("gross_rr_below_2",x["issues"])
        self.assertIn("shift_close_utc_after_signal",x["issues"])
        self.assertIn("invalid_original_geometry",signal_geometry_audit(dict(r,stop_loss=101),10000)["issues"])
        self.assertEqual(signal_geometry_audit(dict(r,entry=None),10000)["status"],"incomplete")
        self.assertEqual(signal_geometry_audit(dict(r,direction="short",entry=100,stop_loss=102,take_profit=94,fta=98),10000)["gross_rr"],3)
        self.assertTrue(report([r])["geometry_audit"]["signal_count"]==1)

if __name__=="__main__":unittest.main()
