import os
import subprocess
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from threading import Event
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch, Mock
import trinity_free_quotes as quotes
import trinity_v2_telegram as bot
import trinity_ledger as ledger
from ops import trinity_v2_release as release


class Hardening(unittest.TestCase):
    def test_slow_provider(self):
        started, finish = Event(), Event()
        def provider(symbols, *args):
            if "A" in symbols:
                started.set()
                finish.wait(5)
            return {}
        with patch.multiple(quotes, CACHE={}, ATTEMPT={}, google=Mock(side_effect=provider),
                            yahoo=Mock(return_value={})), ThreadPoolExecutor(2) as pool:
            slow = pool.submit(quotes.quotes, ["A"])
            try:
                self.assertTrue(started.wait(2))
                pool.submit(quotes.quotes, ["B","A"]).result(timeout=2)
                self.assertEqual(quotes.google.call_args.args[0], {"B"})
            finally:
                finish.set()
            slow.result()

    def test_private_reminders(self):
        store = bot.Store(":memory:")
        self.addCleanup(store.db.close)
        telegram = Mock()
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, TRINITY_CALENDAR_DIR=d, TRINITY_TWO_USER="1"):
            for day in [16,17,17]:
                bot.operator_reminders(store,datetime(2026,12,day,9))
            store.flush(telegram)
            telegram.send.assert_called_once()
            self.assertIsNone(telegram.send.call_args.args[1])
            self.assertIn("2027.json",telegram.send.call_args.args[0])
            calendar = Path(d)/"2027.json"
            calendar.write_text("[]")
            bot.operator_reminders(store,datetime(2026,12,18,9))
            calendar.write_text('["2027-01-04"]')
            bot.operator_reminders(store,datetime(2026,12,20,9))
            store.flush(telegram)
            self.assertEqual(telegram.send.call_count,3)
            self.assertIn("backup-two-user",telegram.send.call_args.args[0])

    def test_user_failure_isolated(self):
        with patch("trinity_auth.registered",return_value={"udit":None,"aman":None}), \
             patch.object(ledger,"UserLedger",side_effect=lambda u:u), \
             patch.object(ledger,"close_account",side_effect=[ValueError(),None]) as close,patch("sys.stderr"):
            with self.assertRaisesRegex(Exception,"udit"):
                ledger.close_all_accounts({}, {})
            self.assertEqual([c.args[0] for c in close.call_args_list],["udit","aman"])

    def test_publication_survives_private_failure(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            live=root/"live"
            live.symlink_to(root)
            site=root/"published"
            site.mkdir()
            order=[]
            def close(*args,**kw):
                order.append("close")
                raise subprocess.CalledProcessError(1,"close-all")
            with patch.multiple(release,ACTIVE=root,SRC=root/"app",LIVE=live,verify_code=Mock(),
                    config=Mock(return_value=("origin",None)),rebuild=Mock(),stage=Mock(return_value=site),
                    check_stage=Mock(),load=Mock(return_value={}),two_user_mode=Mock(return_value=True),
                    probe=Mock(side_effect=lambda *a,**k:order.append("probe"))), \
                    patch.object(subprocess,"run",side_effect=close),patch("sys.stderr") as err:
                release.refresh()
                self.assertEqual(order,["probe","close"])
                self.assertEqual(live.resolve(),site)
                self.assertTrue(err.write.called)
