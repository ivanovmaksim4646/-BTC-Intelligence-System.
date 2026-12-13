import unittest
from src.tda_contact_evidence import contact_episodes, shift_evidence

def bar(i,l,h,c=None):
    return {"t":i*900,"l":l,"h":h,"c":(l+h)/2 if c is None else c}

class ContactTests(unittest.TestCase):
    def zone(self,d="long"):
        return dict(direction=d,low=90,high=100,available_at=0)
    def test_occupancy_and_reentry(self):
        b=[bar(0,101,110),bar(1,96,105),bar(2,92,99),bar(3,101,107),bar(4,95,104)]
        e=contact_episodes(b,self.zone(),4500)
        self.assertEqual([x["contacts"] for x in e],[2,1])
        self.assertEqual(e[0]["extreme"],92)
        self.assertEqual(e[1]["approach"],"above")
    def test_short_and_equal_extremes(self):
        b=[bar(0,80,89),bar(1,85,98),bar(2,90,103),bar(3,95,103)]
        e=contact_episodes(b,self.zone("short"),3600)[0]
        self.assertEqual((e["approach"],e["extreme"],e["extreme_times"]),("below",103,[1800,2700]))
    def test_future_excluded(self):
        b=[bar(0,101,110),bar(1,95,105),bar(2,80,100)]
        self.assertEqual(contact_episodes(b,self.zone(),1800)[0]["extreme"],95)
    def test_gap_not_confirmed_retest(self):
        b=[bar(0,101,110),bar(2,95,105)]
        e=contact_episodes(b,self.zone(),2700)[0]
        self.assertTrue(e["history_gap"])
        self.assertEqual(e["approach"],"unknown")
    def test_wrong_side_is_recorded_not_silently_accepted(self):
        b=[bar(0,80,89),bar(1,85,95)]
        self.assertEqual(contact_episodes(b,self.zone(),1800)[0]["approach"],"below")
    def test_zone_not_yet_available(self):
        z=self.zone();z["available_at"]=1800
        self.assertEqual(contact_episodes([bar(0,90,95),bar(1,90,95)],z,1800),[])

class ShiftTests(unittest.TestCase):
    def test_wick_not_break_first_body_break(self):
        b=[bar(0,95,110),bar(1,90,100),bar(2,95,112,109),bar(3,100,115,112)]
        self.assertEqual(shift_evidence(b,"long",0,110,900,900,3600)["status"],"first_body_break")
    def test_short_mirror(self):
        b=[bar(0,90,105),bar(1,100,110),bar(2,88,105,91),bar(3,85,100,88)]
        self.assertEqual(shift_evidence(b,"short",0,90,900,900,3600)["status"],"first_body_break")
    def test_repeat_break(self):
        b=[bar(1,90,100),bar(2,100,115,112),bar(3,100,116,113)]
        self.assertEqual(shift_evidence(b,"long",0,110,900,900,3600)["status"],"not_first_break")
    def test_early_break(self):
        b=[bar(1,90,115,112),bar(2,100,116,113)]
        self.assertEqual(shift_evidence(b,"long",0,110,900,900,2700)["status"],"break_precedes_reaction_or_confirmation")
    def test_missing_history(self):
        self.assertEqual(shift_evidence([bar(2,100,115,112)],"long",0,110,900,900,2700)["status"],"missing_history")
    def test_unconfirmed_anchor(self):
        self.assertEqual(shift_evidence([],"long",0,110,3600,900,2700)["status"],"invalid_chronology")

if __name__=="__main__": unittest.main()
