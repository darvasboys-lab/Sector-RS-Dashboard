"""Encrypt a browser export before backing it up to the public GitHub repo.
No plaintext portfolio data is written into a Git worktree.
"""
import argparse, base64, getpass, json, os, subprocess, tempfile
from pathlib import Path
from datetime import datetime, timezone
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
ROOT=Path(__file__).resolve().parent
BRANCH="backup/trinity-encrypted-portfolio"
REF="refs/heads/"+BRANCH

def cipher(password,salt):
    key=Scrypt(salt=salt,length=32,n=2**17,r=8,p=1).derive(password.encode("utf-8"))
    return Fernet(base64.urlsafe_b64encode(key))

def validate(raw):
    d=json.loads(raw)
    if d.get("version")!=1 or not isinstance(d.get("values"),dict):
        raise ValueError("Not a SectorRS browser settings export")
    values=d["values"]
    for key in ("SectorRS.strategyG.v1","SectorRS.actualPortfolio.v1"):
        if not isinstance(values.get(key),str) or not isinstance(json.loads(values[key]),dict):
            raise ValueError("Export is missing holdings or actual portfolio ledger: "+key)

def git(*args,cwd=ROOT):
    subprocess.run(["git",*args],cwd=cwd,check=True)

def backup(source):
    raw=source.read_bytes()
    validate(raw)
    print("Selected export:",source.name)
    print("Modified:",datetime.fromtimestamp(source.stat().st_mtime).isoformat(timespec="seconds"))
    if input("Is this your latest portfolio export? Type YES: ").strip()!="YES":
        raise SystemExit("Backup cancelled")
    password=getpass.getpass("New backup passphrase (at least 20 characters; keep it safe): ")
    if len(password)<20 or password!=getpass.getpass("Repeat passphrase: "):
        raise SystemExit("Passphrase too short or does not match")
    salt=os.urandom(16)
    f=cipher(password,salt)
    token=f.encrypt(raw)
    if f.decrypt(token)!=raw:raise RuntimeError("Encryption verification failed")
    envelope={"version":1,"kdf":"scrypt-131072-8-1","salt":base64.b64encode(salt).decode(),"ciphertext":token.decode()}
    git("fetch","origin",REF)
    with tempfile.TemporaryDirectory(prefix="trinity-encrypted-") as tmp:
        work=Path(tmp)/"work"
        git("worktree","add","--detach",str(work),"FETCH_HEAD")
        try:
            folder=work/"encrypted_portfolio_backups";folder.mkdir(exist_ok=True)
            name=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".json"
            p=folder/name
            p.write_text(json.dumps(envelope,separators=(",",":")),encoding="utf-8")
            git("add",str(p.relative_to(work)),cwd=work)
            git("commit","-m","Encrypted Trinity portfolio checkpoint",cwd=work)
            git("push","origin","HEAD:"+REF,cwd=work)
            print("BACKUP SAVED ON GITHUB:",BRANCH+"/"+str(p.relative_to(work)))
        finally:
            git("worktree","remove","--force",str(work))
    print("Keep the passphrase separately. GitHub cannot recover it.")

def restore(source,destination):
    if destination.resolve().is_relative_to(ROOT):raise ValueError("Restore outside the Git repository")
    envelope=json.loads(source.read_text(encoding="utf-8"))
    if envelope.get("version")!=1 or envelope.get("kdf")!="scrypt-131072-8-1":raise ValueError("Unknown backup format")
    salt=base64.b64decode(envelope["salt"],validate=True)
    try:raw=cipher(getpass.getpass("Backup passphrase: "),salt).decrypt(envelope["ciphertext"].encode())
    except InvalidToken:raise SystemExit("Wrong passphrase or damaged encrypted backup")
    validate(raw)
    with destination.open("xb") as f:f.write(raw)
    print("Restored browser settings export:",destination)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("source",nargs="?",type=Path)
    ap.add_argument("--restore",type=Path,metavar="OUTPUT_JSON")
    args=ap.parse_args()
    if args.restore:
        if not args.source:ap.error("Specify the encrypted backup file")
        restore(args.source,args.restore);return
    source=args.source
    if source is None:
        candidates=list((Path.home()/"Downloads").glob("SectorRS-browser-settings*.json"))
        if not candidates:raise SystemExit("Export browser settings from Trinity first, then rerun.")
        source=max(candidates,key=lambda p:p.stat().st_mtime)
    backup(source)

if __name__=="__main__":main()
