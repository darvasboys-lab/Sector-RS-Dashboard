"""Operator-only logical archive. No cookies, live sessions or Telegram links."""
from contextlib import closing, ExitStack
import getpass
import hashlib
import json
import os
from pathlib import Path
import secrets
import tempfile

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import trinity_auth as auth
from trinity_ledger import Ledger, UserLedger, replay, require

FORMAT = b"Trinity two users v1"


def cipher(password, salt):
    require(len(password) >= 16, "Use a separate passphrase of at least 16 characters")
    return AESGCM(hashlib.scrypt(password.encode(), salt=salt, n=32768, r=8, p=1,
                                dklen=32, maxmem=67108864))


def snapshot():
    with auth.transaction() as db, ExitStack() as stack:
        users = [dict(row) for row in db.execute("SELECT id,setup,salt,pw,recovery FROM users")]
        require({r["id"] for r in users} == set(auth.USERS))
        books = {}
        for row in users:
            for k in ("pw", "salt"):
                if row[k] is not None:
                    row[k] = row[k].hex()
            ledger = UserLedger(row["id"])
            conn = stack.enter_context(closing(ledger.connect()))
            conn.execute("BEGIN IMMEDIATE")
            events = ledger.read(conn)
            replay(events)
            books[row["id"]] = events
        return dict(users=users, books=books, migrated=[row[0] for row in db.execute("SELECT owner FROM migration")])


def unpack(data, password):
    require(data.startswith(FORMAT))
    data = data[len(FORMAT):]
    return json.loads(cipher(password, data[:16]).decrypt(data[16:28], data[28:], FORMAT))


def backup(dest, password):
    require(not dest.resolve().is_relative_to("/var/www"))
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    payload = snapshot()
    data = FORMAT + salt + nonce + cipher(password, salt).encrypt(nonce, json.dumps(payload).encode(), FORMAT)
    with open(dest, "xb", opener=lambda p,f: os.open(p,f,0o600)) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    require(unpack(dest.read_bytes(), password) == payload, "Archive verification failed")


def restore(source, dest, password):
    dest = dest.resolve()
    require(not dest.exists() and not dest.is_relative_to("/var/www"), "Choose a new private directory")
    payload = unpack(source.read_bytes(), password)
    require({row["id"] for row in payload["users"]} == set(auth.USERS))
    with tempfile.TemporaryDirectory(dir=dest.parent) as folder:
        root = Path(folder)
        auth.initialize(root)
        with auth.transaction(root=root) as db:
            db.executemany("INSERT INTO migration VALUES(?)", [(u,) for u in payload["migrated"]])
            for r in payload["users"]:
                uid = r["id"]
                db.execute("UPDATE users SET setup=?,salt=?,pw=?,recovery=? WHERE id=?",
                           (r["setup"], bytes.fromhex(r["salt"]) if r["salt"] else None,
                            bytes.fromhex(r["pw"]) if r["pw"] else None,r["recovery"],uid))
                UserLedger(uid, root/"accounts").import_events(payload["books"][uid])
        root.rename(dest)


def migrate(source, key, owner):
    require(owner in auth.USERS and key and source and auth.private(key))
    require((source/"actual-v2.sqlite3").is_file() and (source/"actual-v2.enc").is_file())
    old = Ledger(source,key.read_bytes())
    with auth.transaction() as db, closing(old.connect()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        events = old.read(conn)
        require(events and events == old.decrypt(old.backup.read_bytes()), "Check the legacy backup")
        require(not db.execute("SELECT 1 FROM migration").fetchone(), "Already migrated")
        UserLedger(owner).import_events(events)
        db.execute("INSERT INTO migration VALUES(?)",(owner,))


def operate(args):
    if args.action == "migrate-single":
        return migrate(args.source, args.key, args.owner)
    require(args.dest, "Specify --dest")
    require(os.isatty(0), "Use a private terminal")
    password = getpass.getpass("Backup passphrase: ")
    if args.action == "backup-two-user":
        require(password == getpass.getpass("Repeat passphrase: "))
        backup(args.dest,password)
    else:
        require(args.source, "Specify --source")
        restore(args.source,args.dest,password)
    print("Verified", args.dest)
