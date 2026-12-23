"""Install the reviewed Breadth-only frontend on an existing verified release.
The active model, price cache, sealed snapshots, account files and services are
not rebuilt or modified. The existing live site must pass its integrity checks.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import fcntl
import time

ASSET = "eligible_breadth.js"
NEW = "a32ca5f404ec04b5846ac4ceb12b7fa2668d73d465008704d8e72b6beda9fc6e"
MANIFEST = "ops/v2-release.json"


def check(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    check(path.is_file() and not path.is_symlink(), f"Missing or linked file: {path.name}")
    return path.read_bytes()


def atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        p = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            p.chmod(path.stat().st_mode & 0o777 if path.exists() else 0o600)
            os.replace(p, path)
        finally:
            p.unlink(missing_ok=True)


def update(r, payload):
    check(sha(payload) == NEW, "Unexpected Breadth source hash")
    # All callers hold the same release lock as normal refresh/deploy.
    slot = r.ACTIVE.resolve(strict=True)
    app = slot / "app"
    prior = r.LIVE.resolve(strict=True)
    check(r.ACTIVE.is_symlink() and slot.parent == r.V2 and slot.name.startswith("slot-"),
          "Expected active V2 slot")
    check(r.LIVE.is_symlink() and prior.parent == r.WEB and prior.name.startswith("release-tmv2-"),
          "Expected active V2 web release")
    r.verify_code(app)
    day = r.verify_feed(prior)
    record_path = slot / "web.json"
    record_old = read(record_path)
    record = json.loads(record_old)
    prior_files = r.files(prior)
    check(record["site"] == str(prior) and record["day"] == day and record["files"] == prior_files,
          "Published web checkpoint does not match the live release")
    check(not any(p.is_symlink() for p in prior.rglob("*")), "Linked live web asset")
    source = app / ASSET
    manifest = app / MANIFEST
    original = read(source)
    manifest_old = read(manifest)
    meta = json.loads(manifest_old)
    old = sha(original)
    check(meta["files"][ASSET] == old and read(prior / ASSET) == original,
          "Unexpected active Breadth asset")
    page = read(prior / "rs_leadership.html").decode("utf-8")
    old_url = f"/_ui/{old}/{ASSET}"
    new_url = f"/_ui/{NEW}/{ASSET}"
    check(page.count('src="' + old_url + '"') == 1 and
          read(prior / old_url.lstrip("/")) == original,
          "Expected content-addressed Breadth asset")
    if old == NEW:
        print(f"Already installed. Published session: {day}")
        return
    subprocess.run(["node", "--check", "-"], input=payload, check=True)
    origin = r.config()[0]
    r.probe(origin, account=True)
    r.health()
    # Keep a private recovery copy and never overwrite the former web release.
    backup = Path(tempfile.mkdtemp(dir=r.V2, prefix="breadth-backup-"))
    (backup / ASSET).write_bytes(original)
    (backup / "manifest.json").write_bytes(manifest_old)
    (backup / "web.json").write_bytes(record_old)
    dest = Path(tempfile.mkdtemp(dir=r.WEB, prefix="release-tmv2-"))
    switched = False
    try:
        shutil.copytree(prior, dest, dirs_exist_ok=True)
        target = dest / new_url.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        check(not target.exists() or read(target) == payload, "Existing new asset differs")
        target.write_bytes(payload)
        (dest / ASSET).write_bytes(payload)
        (dest / "rs_leadership.html").write_text(page.replace('src="' + old_url + '"', 'src="' + new_url + '"'), encoding="utf-8")
        for p in dest.rglob("*"):
            p.chmod(0o755 if p.is_dir() else 0o644)
        dest.chmod(0o755)
        new_files = r.files(dest)
        changed = {ASSET, "rs_leadership.html", new_url.lstrip("/")}
        check(set(prior_files) <= set(new_files) and set(new_files) - set(prior_files) <= changed
              and all(new_files[n] == digest for n,digest in prior_files.items() if n not in changed),
              "Unexpected web content change")
        check(r.verify_feed(dest) == day, "Published model changed")
        check(r.ACTIVE.resolve() == slot and r.LIVE.resolve() == prior, "Release changed during update")
        meta["files"][ASSET] = NEW
        atomic(source, payload)
        atomic(manifest, (json.dumps(meta, indent=2) + "\n").encode())
        r.verify_code(app)
        record.update(site=str(dest), files=new_files)
        atomic(record_path, json.dumps(record, sort_keys=True).encode())
        r.switch(r.LIVE, dest)
        switched = True
        r.probe(origin, account=True)
        code = r.run(*r.probe_args(origin), "-o", "/dev/null", "-w", "%{http_code}", origin + new_url)
        check(code in ("302", "401", "403"), "New asset is not protected as expected")
        r.health()
        check(r.files(r.LIVE.resolve()) == new_files and r.ACTIVE.resolve() == slot, "Live release mismatch")
    except BaseException:
        if switched or r.LIVE.resolve() == dest:
            r.switch(r.LIVE, prior)
        atomic(source, original)
        atomic(manifest, manifest_old)
        atomic(record_path, record_old)
        r.verify_code(app)
        r.probe(origin, account=True)
        print("Previous published web and code restored.", file=sys.stderr)
        raise
    print("ACTIVE: Breadth chart, historical guide and Read full study")
    print("Published verified market session:", day, "(unchanged)")
    print("Strategy, account state and services unchanged; price-revision guard remains enabled.")
    print("Recovery copy:", backup)


def main():
    check(os.getuid() != 0 and len(sys.argv) == 2, "Use the existing service-user SSH terminal and pass the checked release package")
    os.umask(0o077)
    package = Path(sys.argv[1]).resolve(strict=True)
    base = Path.home() / "Trinity"
    v2 = base / "v2"
    check(package.parent == base and package.name.startswith("production-"), "Expected verified production package")
    payload = read(package / ASSET)
    check(sha(payload) == NEW, "Expected reviewed Breadth release")
    for k in list(os.environ):
        if k.startswith("TRINITY_"):
            del os.environ[k]
    os.environ.update(TRINITY_TWO_USER="1", TRINITY_AUTH_DIR=str(v2/"auth"),
                      TRINITY_ACCOUNTS_DIR=str(v2/"accounts"), TRINITY_CALENDAR_DIR=str(v2/"calendar"))
    check((v2/"auth/users.sqlite3").is_file(), "Expected two-user installation")
    with (v2/"release.lock").open("a") as lock:
        # Wait without changing timer or stopping services; a refresh uses the same lock.
        deadline = time.monotonic() + 300
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                check(time.monotonic() < deadline, "Release lock busy; no changes made")
                time.sleep(1)
        app = (v2/"current").resolve(strict=True)/"app"
        sys.path[:0] = [str(app), str(app/"ops")]
        import trinity_v2_release as release
        update(release, payload)
        # Read the candidate feed rejection for follow-up; never publish that feed.
        candidates = sorted((p for p in v2.glob("slot-*/app/trinity_v2_panel_data.js")
                             if p.is_file() and not p.is_symlink()),
                            key=lambda p: p.stat().st_mtime, reverse=True)
        for p in candidates:
            try:
                panel=release.load(p.parent, "trinity_v2_panel_data", "STRATEGY_G_PANEL_DATA")
                affected=sorted(set(panel.get("adjustedSymbols") or ()) -
                                set(panel.get("quarantinedSymbols") or ()))
                if affected:
                    print("REVIEW REQUIRED:", panel.get("date"), "historical price revisions in ranked symbols:", ", ".join(affected))
                    break
            except (OSError, ValueError, RuntimeError):
                continue


if __name__ == "__main__":
    main()
