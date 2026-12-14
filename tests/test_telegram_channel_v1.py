import datetime as dt
import unittest
from unittest.mock import patch
from src.telegram_channel_v1 import deliver, valid_destination

class PrivateChannelTests(unittest.TestCase):
    def test_isolation(self):
        self.assertTrue(valid_destination("-10012345","12345"))
        self.assertFalse(valid_destination("-10012345","-10012345"))
        self.assertFalse(valid_destination("12345","12345"))
        self.assertFalse(valid_destination("-10012345",""))
    @patch("src.telegram_channel_v1.paper_candidate",return_value={"id":"signal","text":"PAPER"})
    @patch("src.telegram_channel_v1.candidate",return_value={"source":"OKX Spot","direction":"FLOW BUY ANOMALY","end_ms":100,"text":"ANOMALY"})
    def test_no_duplicates(self,flow,paper):
        state={};messages=[]
        now=dt.datetime.now(dt.timezone.utc)
        for _ in range(2):deliver([{}],{},state,now,messages.append,lambda _:None)
        self.assertEqual(messages,["PAPER","ANOMALY"])
    @patch("src.telegram_channel_v1.paper_candidate",return_value=None)
    @patch("src.telegram_channel_v1.candidate",return_value=None)
    def test_no_ordinary_watch(self,flow,paper):
        messages=[]
        deliver([{}],{}, {},dt.datetime.now(dt.timezone.utc),messages.append,lambda _:None)
        self.assertEqual(messages,[])
    @patch("src.telegram_channel_v1.paper_candidate",return_value={"id":"signal","text":"PAPER"})
    def test_failure_does_not_mark_sent(self,paper):
        def fail(_):raise RuntimeError("network")
        state={}
        with self.assertRaises(RuntimeError):deliver([{}],None,state,dt.datetime.now(dt.timezone.utc),fail,lambda _:None)
        self.assertEqual(state["paper_ids"],[])

if __name__=="__main__":unittest.main()
