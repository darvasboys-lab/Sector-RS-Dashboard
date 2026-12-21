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
    def test_deploy_lock(self):
        import fcntl
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "release.lock"
            with path.open("a") as holder, path.open("a") as deploy:
                fcntl.flock(holder, fcntl.LOCK_EX)
                with self.assertRaises(BlockingIOError):
                    release.acquire_release_lock(deploy, "refresh")
                with self.assertRaisesRegex(SystemExit, "did not start"):
                    release.acquire_release_lock(deploy, "deploy", timeout=0)
                with patch.object(release.time, "sleep", side_effect=lambda _: fcntl.flock(holder, fcntl.LOCK_UN)) as sleep:
                    release.acquire_release_lock(deploy, "deploy")
                    sleep.assert_called_once()
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(holder, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with path.open("a") as free:
                release.acquire_release_lock(free, "deploy", timeout=0)

    def test_production_session_regression(self):
        from datetime import datetime
        import open_dashboard as dashboard
        fri,mon,tue="2026-12-18","2026-12-21","2026-12-22"
        target=dashboard.production_target
        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ",TRINITY_CALENDAR_DIR=folder):
            def at(day,clock):
                return datetime.fromisoformat(day+"T"+clock+"+05:30")
            night=at(tue,"01:00")
            self.assertEqual(target(night,fri,mon,True),mon)
            self.assertEqual(target(night,fri,fri,True),mon)
            self.assertEqual(target(night,fri,mon,False),mon)
            self.assertEqual(target(at(mon,"15:44"),fri,fri,True),fri)
            self.assertEqual(target(at(mon,"15:45"),mon,fri,True),mon)
            self.assertEqual(target(at("2026-12-20","17:00"),fri,fri,True),fri)
            with self.assertRaises(RuntimeError):
                target(night,tue,mon,True)
            with self.assertRaises(RuntimeError):
                target(night,fri,tue,True)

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
