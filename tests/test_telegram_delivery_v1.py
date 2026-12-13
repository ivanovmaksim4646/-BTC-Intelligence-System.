import datetime as dt
import io
import json
import unittest
from src.telegram_delivery_v1 import candidate,send

class TelegramDeliveryTests(unittest.TestCase):
    def fixture(self):
        now=dt.datetime(2026,11,28,15,35,tzinfo=dt.timezone.utc)
        end=int(now.timestamp()*1000)
        return now,{"generated_at_utc":now.isoformat(),"okx_spot_persistence":{
            "source":"OKX BTC-USDT","status":"observed","coverage":"volume_reconciled_not_sequence_certified",
            "direction":"WATCH LONG","end_ms":end,"blocks":[
                {"end_ms":end-(3-i)*900000,"pressure":.5 if i>=2 else .2,"delta_btc":40 if i>=2 else 2,"price_return":.001}
                for i in range(4)]}}
    def test_candidate(self):
        now,doc=self.fixture()
        self.assertIn("FLOW BUY ANOMALY",candidate(doc,now)["text"])
        self.assertTrue(candidate(doc,now)["text"].startswith("⚠️ BTC | FLOW BUY ANOMALY"))
        self.assertNotIn("ТОРГОВИЙ СИГНАЛ",candidate(doc,now)["text"])
        self.assertIsNone(candidate(doc,now+dt.timedelta(minutes=8)))
    def test_missing_block(self):
        now,doc=self.fixture()
        doc["okx_spot_persistence"]["blocks"].pop()
        self.assertIsNone(candidate(doc,now))
    def test_send_mock(self):
        def fake(req,timeout):
            self.assertEqual(json.loads(req.data)["chat_id"],"123")
            self.assertEqual(timeout,10)
            self.assertFalse(json.loads(req.data)["disable_notification"])
            return io.BytesIO(b'{"ok":true,"result":{"message_id":42}}')
        self.assertEqual(send("123:dummy","123","TEST",fake),42)
    def test_silent_analytics(self):
        def fake(req,timeout):
            self.assertTrue(json.loads(req.data)["disable_notification"])
            return io.BytesIO(b'{"ok":true,"result":{"message_id":43}}')
        self.assertEqual(send("123:dummy","123","ANOMALY",fake,silent=True),43)

    def test_routine_and_nonexceptional_flow_suppressed(self):
        now,doc=self.fixture()
        blocks=doc["okx_spot_persistence"]["blocks"]
        for b in blocks: b.update(pressure=.2,delta_btc=2)
        self.assertIsNone(candidate(doc,now))
        for b in blocks: b.update(pressure=.5,delta_btc=40)
        self.assertIsNone(candidate(doc,now))
        for b in blocks[:2]: b.update(pressure=.1,delta_btc=2)
        self.assertIsNotNone(candidate(doc,now))
        blocks[-1]["delta_btc"]=19
        self.assertIsNone(candidate(doc,now))

    def test_bad_provider_response(self):
        with self.assertRaises(ValueError):
            send("123:dummy","123","TEST",lambda *a,**k:io.BytesIO(b'{"ok":false}'))


    def test_paper_html_format_and_escape(self):
        def fake(req,timeout):
            p=json.loads(req.data)
            self.assertEqual(p["parse_mode"],"HTML")
            self.assertIn("<b>🚨 🔴 BTC PAPER SHORT</b>",p["text"])
            self.assertIn("<b>Entry 100</b>",p["text"])
            self.assertIn("&lt;unsafe&gt; &amp;",p["text"])
            self.assertNotIn("<unsafe>",p["text"])
            return io.BytesIO(b'{"ok":true,"result":{"message_id":42}}')
        self.assertEqual(send("123:dummy","123","🚨 🔴 BTC PAPER SHORT\n\nEntry 100\n<unsafe> &",fake),42)

    def test_paper_only_admitted_and_net_rr(self):
        from src.telegram_delivery_v1 import paper_candidate
        now,_=self.fixture()
        start=int(now.timestamp())+300
        row={"source":"OKX BTC-USDT-SWAP","paper_only":True,"status":"pending",
             "direction":"long","id":"a"*24,"issued_at_utc":now.isoformat(),
             "eligible_from":start,"pending_policy":"structure_v1","entry":60000,
             "stop_loss":59400,"take_profit":61800,"cost_bps":14}
        msg=paper_candidate(row,now)["text"]
        self.assertTrue(msg.startswith("🚨 🟢 BTC PAPER LONG"))
        self.assertIn("Entry ",msg)
        self.assertIn("SL ",msg)
        self.assertIn("TP ",msg)
        self.assertIn("Ліміт до інвалідації",msg)
        self.assertNotIn("Ліміт до  ",msg)
        short=dict(row,direction="short",stop_loss=60600,take_profit=58200)
        self.assertTrue(paper_candidate(short,now)["text"].startswith("🚨 🔴 BTC PAPER SHORT"))
        self.assertIsNone(paper_candidate(dict(row,status="expired"),now))
        self.assertIsNone(paper_candidate(dict(row,paper_only=False),now))
        self.assertIsNone(paper_candidate(dict(row,take_profit=60600),now))
        self.assertIsNone(paper_candidate(row,now+dt.timedelta(minutes=8)))


    def test_watch_summary_higher_tf_conflict_and_futures(self):
        now,doc=self.fixture()
        end=int(now.timestamp()*1000)
        def window(n,d,v):
            return {"coverage":"volume_reconciled_not_sequence_certified",
                    "end_ms":end,"start_ms":end-n*300000,
                    "required_m5":n,"reconciled_m5":n,
                    "delta_btc_reconciled":str(d),"volume_btc_reconciled":str(v)}
        doc["okx_reconciled_flow"]={"classification":"volume_reconciled_rest_research_only",
            "end_ms":end,"instruments":{
                "BTC-USDT":{"rolling_windows":{"1h":window(12,10,40),"4h":window(48,-20,100)}},
                "BTC-USDT-SWAP":{"rolling_windows":{"15m":window(3,-10,40),"1h":window(12,20,100)}}}}
        from src.telegram_delivery_v1 import watch_summary
        msg=watch_summary(doc,doc["okx_spot_persistence"]["blocks"],end,1,True)
        self.assertIn("M15 +40.00 (+50%)",msg)
        self.assertIn("H1 +10.0, H4 -20.0",msg)
        self.assertIn("розбіжність",msg)
        self.assertIn("Проти H4 потоку",msg)
        doc["okx_reconciled_flow"]["instruments"]["BTC-USDT"]["rolling_windows"]["4h"]["end_ms"]-=300000
        self.assertIn("H4 н/д",watch_summary(doc,doc["okx_spot_persistence"]["blocks"],end,1,True))

    def test_watch_summary_no_missing_context_invention(self):
        now,doc=self.fixture()
        from src.telegram_delivery_v1 import watch_summary
        msg=watch_summary(doc,doc["okx_spot_persistence"]["blocks"],int(now.timestamp()*1000),1,True)
        self.assertIn("H1 н/д, H4 н/д",msg)
        self.assertIn("неповні дані",msg)
        self.assertIn("Контекст неповний",msg)
        self.assertNotIn("WATCH, не вхід",msg)
        self.assertLess(len(msg),220)


    def test_divergence_is_not_directional_watch(self):
        now,doc=self.fixture()
        for b in doc["okx_spot_persistence"]["blocks"]:
            b["price_return"]=-.001
        item=candidate(doc,now)
        self.assertEqual(item["direction"],"FLOW BUY DIVERGENCE ANOMALY")
        self.assertNotIn("WATCH LONG",item["text"])
        self.assertIn("ціна проти потоку",item["text"])

    def test_real_20261129_session_sweep_causal_prefix(self):
        # Actual OKX SWAP M15 closed candles, copied from the verified snapshot.
        # Timestamps are opening times; Poland 08:55 precedes M15 close 09:00.
        bars=json.loads("[{\"t\":1795914000,\"o\":59207.9,\"h\":59241.6,\"l\":59150.7,\"c\":59180},{\"t\":1795914900,\"o\":59180,\"h\":59214.9,\"l\":59102.7,\"c\":59144},{\"t\":1795915800,\"o\":59144,\"h\":59200,\"l\":59114.4,\"c\":59196.1},{\"t\":1795916700,\"o\":59196.1,\"h\":59253,\"l\":59186.1,\"c\":59211.7},{\"t\":1795917600,\"o\":59211.7,\"h\":59375.7,\"l\":59211.7,\"c\":59283.4},{\"t\":1795918500,\"o\":59283.4,\"h\":59350,\"l\":59258.9,\"c\":59262},{\"t\":1795919400,\"o\":59262,\"h\":59300,\"l\":59198.7,\"c\":59300},{\"t\":1795920300,\"o\":59299.9,\"h\":59345,\"l\":59270.7,\"c\":59316.2},{\"t\":1795921200,\"o\":59316.2,\"h\":59401.5,\"l\":59316.1,\"c\":59373},{\"t\":1795922100,\"o\":59373,\"h\":59400,\"l\":59262.8,\"c\":59306.7},{\"t\":1795923000,\"o\":59306.8,\"h\":59306.8,\"l\":59233.5,\"c\":59234.1},{\"t\":1795923900,\"o\":59234.2,\"h\":59304.1,\"l\":59215.6,\"c\":59262.1},{\"t\":1795924800,\"o\":59262.1,\"h\":59296.3,\"l\":59232,\"c\":59276.4},{\"t\":1795925700,\"o\":59276.5,\"h\":59328.1,\"l\":59244.3,\"c\":59290},{\"t\":1795926600,\"o\":59289.9,\"h\":59319.6,\"l\":59244.8,\"c\":59258.7},{\"t\":1795927500,\"o\":59258.7,\"h\":59327.7,\"l\":59253.8,\"c\":59295.9},{\"t\":1795928400,\"o\":59295.8,\"h\":59395.4,\"l\":59279.1,\"c\":59377.6},{\"t\":1795929300,\"o\":59377.5,\"h\":59521,\"l\":59377.5,\"c\":59407.7},{\"t\":1795930200,\"o\":59407.8,\"h\":59539.7,\"l\":59352,\"c\":59493.4},{\"t\":1795931100,\"o\":59493.4,\"h\":59598.4,\"l\":59463,\"c\":59544.7},{\"t\":1795932000,\"o\":59544.8,\"h\":59590,\"l\":59460.3,\"c\":59469.1},{\"t\":1795932900,\"o\":59469.1,\"h\":59510,\"l\":59444.8,\"c\":59500},{\"t\":1795933800,\"o\":59500,\"h\":59540,\"l\":59456.5,\"c\":59472.7},{\"t\":1795934700,\"o\":59472.7,\"h\":59532.8,\"l\":59422.4,\"c\":59440},{\"t\":1795935600,\"o\":59439.9,\"h\":59485.6,\"l\":59378.5,\"c\":59484.1},{\"t\":1795936500,\"o\":59484.1,\"h\":59554.9,\"l\":59452.5,\"c\":59540.2},{\"t\":1795937400,\"o\":59540.3,\"h\":59630.5,\"l\":59483.5,\"c\":59483.5},{\"t\":1795938300,\"o\":59483.5,\"h\":59483.5,\"l\":59302.7,\"c\":59350.2},{\"t\":1795939200,\"o\":59350.1,\"h\":59350.1,\"l\":59243.9,\"c\":59296},{\"t\":1795940100,\"o\":59295.9,\"h\":59304.5,\"l\":58350.6,\"c\":58795.7}]")
        def feed_at(close):
            now=dt.datetime.fromtimestamp(close,dt.timezone.utc)
            return now,{"generated_at_utc":now.isoformat(),
                "chart_snapshot":{"status":"verified_subset","source":"OKX BTC-USDT-SWAP",
                    "collected_at_utc":now.isoformat(),"timeframes":{"15m":{"bars":[b for b in bars if b["t"]+900<=close]}}}}
        # At 08:55 the sweep is confirmed, but the M15 shift/FVG is not.
        now,doc=feed_at(1795938900)
        self.assertIsNone(candidate(doc,now))
        # Shift closes 09:00 Warsaw; three-candle FVG closes 09:15.
        now,doc=feed_at(1795939200)
        self.assertIsNone(candidate(doc,now))
        from src.telegram_delivery_v1 import session_structure_candidate
        # Actual November 29 was Sunday: suppress all session alerts.
        self.assertIsNone(session_structure_candidate(doc,now))
        # Same candle sequence shifted to Monday is a synthetic weekday control.
        weekday=now+dt.timedelta(days=1)
        shifted={**doc,"generated_at_utc":weekday.isoformat(),
                 "chart_snapshot":{**doc["chart_snapshot"],"collected_at_utc":weekday.isoformat(),
                 "timeframes":{"15m":{"bars":[{**b,"t":b["t"]+86400} for b in doc["chart_snapshot"]["timeframes"]["15m"]["bars"]]}}}}
        self.assertEqual(session_structure_candidate(shifted,weekday)["direction"],"SETUP SHORT")
        now,doc=feed_at(1795940100)
        self.assertIsNone(candidate(doc,now))
        # No stale or cross-venue retroactive alerts.
        self.assertIsNone(candidate(doc,now+dt.timedelta(minutes=15)))
        doc["chart_snapshot"]["source"]="Binance"
        self.assertIsNone(candidate(doc,now))

    def test_paper_two_loud_messages_and_restart_dedup(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from src import telegram_delivery_v1 as mod
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/"BTC-forward-paper-journal-v1.json").write_text("[{}]")
            env={"BTC_TELEGRAM_ENABLED":"1","BTC_TELEGRAM_PAPER_READY":"1",
                 "BTC_TELEGRAM_WATCH_READY":"0","BTC_TELEGRAM_BOT_TOKEN":"123:dummy",
                 "BTC_TELEGRAM_CHAT_ID":"123"}
            with patch.dict(mod.os.environ,env), patch.object(mod,"DATA",root), patch.object(mod,"STATE",root/"state.json"), patch.object(mod,"paper_candidate",return_value={"id":"a","text":"PAPER SHORT"}), patch.object(mod,"send",side_effect=[1,2]) as sender:
                mod.main()
                mod.main()
                self.assertEqual(sender.call_count,2)
                self.assertEqual(sender.call_args_list[0].args[-1],"PAPER SHORT")
                self.assertIn("PAPER SHORT",sender.call_args_list[1].args[-1])
                self.assertTrue(all(not call.kwargs.get("silent",False) for call in sender.call_args_list))
                self.assertEqual(mod.load(mod.STATE)["paper_repeat_pending"],[])

    def test_blocked_structural_alert_is_single_and_deduplicated(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from src import telegram_delivery_v1 as mod
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/"BTC-forward-paper-journal-v1.json").write_text("[]")
            (root/"BTC-report-feed.json").write_text("{}")
            (root/"BTC-okx-entry-evidence-gate-v1.json").write_text("{}")
            env={"BTC_TELEGRAM_ENABLED":"1","BTC_TELEGRAM_PAPER_READY":"1",
                 "BTC_TELEGRAM_WATCH_READY":"1","BTC_TELEGRAM_BOT_TOKEN":"123:dummy",
                 "BTC_TELEGRAM_CHAT_ID":"123"}
            alert={"episode_id":"short:m15:900","end_ms":900000,"text":"PAPER відхилено"}
            with patch.dict(mod.os.environ,env), patch.object(mod,"DATA",root), patch.object(mod,"STATE",root/"state.json"), patch.object(mod,"blocked_structural_candidate",return_value=alert), patch.object(mod,"send",return_value=1) as sender:
                mod.main()
                mod.main()
                self.assertEqual(sender.call_count,1)
                self.assertEqual(mod.load(mod.STATE)["blocked_structural_episode_ids"],[alert["episode_id"]])
