"""Offline tests for the unified release wiring; no services or network."""
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "ops"))
import trinity_v2_release as release


class UnifiedRelease(unittest.TestCase):
    def test_service_wiring(self):
        for two_users in (False, True):
            with self.subTest(two_users=two_users), tempfile.TemporaryDirectory() as folder:
                path = Path(folder)
                with patch.object(release, "two_user_mode", return_value=two_users):
                    release.service_files(path, "https://dashboard.invalid", "test-owner")
                telegram = (path / "trinity-telegram").read_text()
                state = "trinity-v2-users.sqlite3" if two_users else "trinity-v2.sqlite3"
                expected = f"ExecStart={release.PY} -Bu {release.ACTIVE}/app/ops/telegram_compact.py --run --root {release.LIVE} --state {release.V2}/{state}"
                self.assertEqual([line for line in telegram.splitlines() if line.startswith("ExecStart=")], ["ExecStart=", expected])
                self.assertIn(f"EnvironmentFile={release.OPS}/telegram/bot.env", telegram)
                self.assertEqual("Environment=TRINITY_TWO_USER=1" in telegram, two_users)
                self.assertIn(f"ExecStart={release.PY} -Bu {release.ACTIVE}/app/trinity_free_quotes.py", (path / "trinity-quotes").read_text())
                self.assertIn(f"ExecStart={release.PY} -Bu {release.ACTIVE}/app/ops/trinity_v2_release.py refresh", (path / "trinity-refresh").read_text())

    def test_exact_overlay_against_checkout(self):
        overlay = runpy.run_path(str(ROOT / "ops/telegram_compact.py"))
        # Point only the test invocation at the isolated checkout, never the VM.
        overlay["load"].__globals__.update(APP=ROOT, SOURCE=ROOT / "trinity_v2_telegram.py")
        with patch.object(sys, "path", sys.path.copy()):
            scope = overlay["load"]()
            for name in ("check", "check_design4", "check_holdings_focus"):
                overlay[name](scope)


if __name__ == "__main__":
    unittest.main()
