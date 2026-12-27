import datetime as dt
import unittest
from unittest.mock import patch
from src.telegram_channel_v1 import deliver, valid_destination, main

class PrivateChannelTests(unittest.TestCase):
    def test_isolation(self):
        self.assertTrue(valid_destination("-10012345","12345"))
        self.assertFalse(valid_destination("-10012345","-10012345"))
        self.assertFalse(valid_destination("12345","12345"))
        self.assertFalse(valid_destination("-10012345",""))

    @patch("src.telegram_channel_v1.paper_candidate",return_value={"id":"signal","text":"PAPER"})
    def test_no_duplicates_and_old_state_preserved(self,paper):
        state={"direction":"FLOW BUY ANOMALY","end_ms":100,"source":"OKX Spot","paper_ids":["previous"]}
        messages=[]
        now=dt.datetime.now(dt.timezone.utc)
        for _ in range(2):deliver([{}],state,now,messages.append,lambda _:None)
        self.assertEqual(messages,["PAPER"])
        self.assertEqual(state["paper_ids"],["previous","signal"])
        self.assertEqual(state["end_ms"],100)

    @patch("src.telegram_channel_v1.paper_candidate",return_value=None)
    def test_no_message_without_admitted_signal(self,paper):
        messages=[]
        deliver([{}],{},dt.datetime.now(dt.timezone.utc),messages.append,lambda _:None)
        self.assertEqual(messages,[])

    @patch("src.telegram_channel_v1.paper_candidate",return_value={"id":"signal","text":"PAPER"})
    def test_failure_does_not_mark_sent(self,paper):
        def fail(_):raise RuntimeError("network")
        state={}
        with self.assertRaises(RuntimeError):deliver([{}],state,dt.datetime.now(dt.timezone.utc),fail,lambda _:None)
        self.assertEqual(state["paper_ids"],[])

    @patch("src.telegram_channel_v1.send")
    @patch("src.telegram_channel_v1.load")
    @patch("src.telegram_channel_v1.STATE")
    @patch.dict("os.environ",{"BTC_TELEGRAM_BOT_TOKEN":"dummy","BTC_TELEGRAM_CHANNEL_ID":"-10012345",
                            "BTC_TELEGRAM_CHAT_ID":"12345","BTC_TELEGRAM_PAPER_READY":"0",
                            "BTC_TELEGRAM_WATCH_READY":"1"},clear=True)
    def test_watch_readiness_alone_never_reads_feed_or_sends(self,state,load,send):
        state.exists.return_value=False
        main()
        load.assert_not_called()
        send.assert_not_called()

    @patch("src.telegram_channel_v1.save")
    @patch("src.telegram_channel_v1.send")
    @patch("src.telegram_channel_v1.load")
    @patch("src.telegram_channel_v1.STATE")
    @patch.dict("os.environ",{"BTC_TELEGRAM_BOT_TOKEN":"dummy","BTC_TELEGRAM_CHANNEL_ID":"-10012345",
                            "BTC_TELEGRAM_CHAT_ID":"12345","BTC_TELEGRAM_PAPER_READY":"1",
                            "BTC_TELEGRAM_WATCH_READY":"1"},clear=True)
    def test_only_reads_journal_and_never_report_feed(self,state,load,send,save):
        state.exists.return_value=False
        now=dt.datetime.now(dt.timezone.utc)
        start=(int(now.timestamp())//300+1)*300
        load.return_value=[{"source":"OKX BTC-USDT-SWAP","paper_only":True,"status":"pending",
            "direction":"long","id":"a"*24,"issued_at_utc":now.isoformat(),"eligible_from":start,
            "pending_policy":"structure_v1","entry":10000,"stop_loss":9900,"take_profit":10300,"cost_bps":14}]
        main()
        self.assertEqual(load.call_count,1)
        self.assertEqual(load.call_args.args[0].name,"BTC-forward-paper-journal-v1.json")
        self.assertEqual(send.call_count,1)
        self.assertEqual(send.call_args.args[1],"-10012345")
        self.assertIn("BTC PAPER LONG",send.call_args.args[2])

if __name__=="__main__":unittest.main()
