import datetime as dt
import unittest
from src.paper_signal_context_v1 import snapshot, format_snapshot
from src.forward_paper_journal_v1 import admit
from src.telegram_delivery_v1 import paper_candidate

NOW=dt.datetime(2026,12,12,16,15,tzinfo=dt.timezone.utc)
CLOSE=int(NOW.timestamp())
VENUE="OKX BTC-USDT-SWAP"

def preview(direction="long"):
    return {"source":VENUE,"classification":"paper_signal_preview_only","execution_enabled":False,
            "generated_at_utc":NOW.isoformat(),"decision":direction.upper(),
            "paper_signal":{"direction":direction,"paper_only":True,"entry":100,"stop_loss":99 if direction=="long" else 101,
            "take_profit":104 if direction=="long" else 96,"cost_bps":14,"entry_close_utc":CLOSE,
            "entry_mode":"pending_limit_at_confirmed_shift"}}

def context():
    return {"source":VENUE,"classification":"okx_confluence_research_only",
            "generated_at_utc":NOW.isoformat(),"m5_close_s":CLOSE,
            "structure":{"15m":"bullish","4h":"bearish"},
            "flow":{"15m":{"spot":{"delta_btc":"10","quality":"volume_reconciled_not_sequence_certified"},
                            "futures":{"delta_btc":"-20","quality":"volume_reconciled_not_sequence_certified"}}},
            "conflicts":["spot_futures_disagree_15m"]}

class Tests(unittest.TestCase):
    def test_direction_and_missing(self):
        for direction in ("long","short"):
            s=snapshot(preview(direction),context(),NOW)
            f={x["name"]:x for x in s["factors"]}
            self.assertEqual(f["Spot Delta M15"]["status"],"for" if direction=="long" else "against")
            self.assertEqual(f["Futures Delta M15"]["status"],"against" if direction=="long" else "for")
            self.assertEqual(f["ETF"]["status"],"missing")
            self.assertEqual(f["CVD"]["status"],"missing")
    def test_no_future_or_wrong_candle(self):
        for ctx in (dict(context(),m5_close_s=CLOSE-300),dict(context(),generated_at_utc=(NOW+dt.timedelta(seconds=1)).isoformat())):
            s=snapshot(preview(),ctx,NOW+dt.timedelta(seconds=2))
            self.assertFalse(any(x["status"] in ("for","against") for x in s["factors"]))
    def test_same_admission_and_notification(self):
        p=preview()
        row=admit(p,[],NOW,True)
        old=paper_candidate(row,NOW)
        s=snapshot(p,context(),NOW)
        row["signal_context"]=s
        new=paper_candidate(row,NOW)
        self.assertEqual(old["id"],new["id"])
        self.assertIn("✅ За: Структура M15; Spot Δ M15",new["text"])
        self.assertIn("⚠️ Проти: Структура H4; Futures Δ M15",new["text"])
        self.assertIn("Spot: н/д / +10.0 / н/д / н/д BTC",new["text"])
        self.assertIn("Futures: н/д / -20.0 / н/д / н/д BTC",new["text"])
        self.assertIn("Н/Д:",new["text"])
        self.assertIn("\n\n✅ За:",new["text"])
        self.assertNotIn("Фактори: +",new["text"])
        self.assertLess(len(new["text"]),4096)
        self.assertEqual({k:v for k,v in row.items() if k!="signal_context"},admit(p,[],NOW,True))
    def test_malformed_snapshot_format_safe(self):
        self.assertIn("немає",format_snapshot(None))
