"""Read-only market inputs. Publish only aggregated breadth outside the V2 feed."""
import datetime as dt
import concurrent.futures as futures
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import random
import sys
import tempfile
import time

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
ROOT = Path.home() / "Trinity/v2"
WEB = Path("/var/www/trinity-live")
STORE = ROOT / "breadth"
PUBLIC = "breadth-snapshots.json"
WINDOWS = {"11:00": (11, 0), "15:20": (15, 20)}


def now():
    return dt.datetime.now(IST)


def write(path, data, mode=0o600):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            temp.chmod(mode)
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def encode(obj):
    return json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def publish():
    archive = sorted(STORE.glob("????-??-??_*.json"))[-65:]
    if not archive:
        return
    payload = encode([json.loads(p.read_bytes()) for p in archive])
    with (ROOT/"release.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        site = (WEB/"current").resolve(strict=True)
        slot = (ROOT/"current").resolve(strict=True)
        if site.parent != WEB or not site.name.startswith("release-tmv2-") or slot.parent != ROOT:
            raise RuntimeError("Unknown installation")
        checkpoint = slot/"web.json"
        path = site/PUBLIC
        if path.is_symlink() or checkpoint.is_symlink():
            raise RuntimeError("Unexpected link")
        record = json.loads(checkpoint.read_bytes())
        old = path.read_bytes() if path.exists() else None
        digest = lambda b: hashlib.sha256(b).hexdigest() if b is not None else None
        if record["site"] != str(site) or record["files"].get(PUBLIC) != digest(old):
            raise RuntimeError("Check live web checkpoint")
        if old == payload:
            return
        record["files"][PUBLIC] = digest(payload)
        write(path, payload, 0o644)
        try:
            write(checkpoint, encode(record))
        except BaseException:
            if old is None:
                path.unlink()
            else:
                write(path, old, 0o644)
            raise
        print("Published independent breadth", archive[-1].stem, flush=True)


def window(t):
    for label,(h,m) in WINDOWS.items():
        end = t.replace(hour=h,minute=m,second=0,microsecond=0)
        if end-dt.timedelta(minutes=10) <= t < end:
            return label,end
    return None


def score(above, total):
    count = len(above)
    if not total or count < .95*total:
        raise ValueError(f"Insufficient breadth coverage {count}/{total}")
    pct = [round(100*sum(col)/count, 5) for col in zip(*above)]
    return dict(score=round(sum(pct)/4,4), ema=pct, count=count, total=total)


def prepare(cache, names, target, clock):
    import numpy as np
    from smart_shortlist import freshness
    quality, fresh = freshness(cache.get("refresh_meta"), target, clock, names)
    c = cache["close"].sort_index()
    if (not quality["verified"] or not c.index.is_unique or not c.columns.is_unique
            or str(c.index[-1].date()) != target):
        raise ValueError("Waiting for verified price cache " + target)
    c = c.reindex(columns=names)
    c = c.where(np.isfinite(c) & (c > 0))
    mature = c.count() >= 200
    p = c.iloc[-1]
    h,l = (cache[k].reindex_like(c).iloc[-1] for k in ("high","low"))
    valid = (mature & p.notna() & np.isfinite(h) & np.isfinite(l) & (h>=p)
             & (l<=p) & (l>0) & p.index.isin(fresh))
    # A missing current close must not remove an otherwise mature name from the target.
    total = int(mature.sum())
    if not total or valid.sum() < .95*total:
        raise ValueError(f"Insufficient verified closing prices {valid.sum()}/{total}")
    c = c.loc[:,valid]
    lines = [c.ewm(span=n,adjust=False,min_periods=n).mean().iloc[-1] for n in (10,20,50,200)]
    thresholds = {s:tuple(float(line[s]) for line in lines) for s in c}
    return thresholds,total,score([[p[s]>e for e in row] for s,row in thresholds.items()],total)


def quote(symbol, start, end):
    import yfinance as yf
    try:
        data = yf.Ticker(symbol+".NS").history(period="1d",interval="1m",auto_adjust=False,
                    prepost=False,timeout=5,raise_errors=True)
        bars = data["Close"].dropna()
        stamp = bars.index[-1].to_pydatetime()
        price = float(bars.iloc[-1])
        clock = now()
        if (stamp.tzinfo is not None and start <= stamp < end and clock <= end
                and 0 <= (clock-stamp).total_seconds() <= 180 and math.isfinite(price) and price>0):
            return price,stamp.astimezone(IST).isoformat()
    except Exception as exc:
        if "RateLimit" in type(exc).__name__ or "429" in str(exc):
            raise RuntimeError("Provider rate limit, stopping collection") from None
    return None


def collect(thresholds,total,end):
    start = end-dt.timedelta(minutes=10)
    symbols = list(thresholds)
    random.Random(end.isoformat()).shuffle(symbols)
    found = {}
    pool = futures.ThreadPoolExecutor(max_workers=4)
    pending = {}
    def drain(timeout):
        if not pending:
            return
        for f in futures.wait(pending,timeout=timeout,return_when=futures.FIRST_COMPLETED).done:
            s = pending.pop(f)
            value = f.result()
            if value:
                found[s] = value
    try:
        # Aim to finish the first pass in 8m40s, leaving time for bounded retries.
        for attempt in range(2):
            missing = [s for s in symbols if s not in found]
            for s in missing:
                if now() >= end-dt.timedelta(seconds=6):
                    break
                while len(pending)>=4 and now()<end:
                    drain(.25)
                if now()>=end:
                    break
                pending[pool.submit(quote,s,start,end)] = s
                time.sleep(max(.5,520/len(symbols)))
                drain(0)
            while pending and now()<end:
                drain(.25)
            if len(found)==len(symbols):
                break
    finally:
        pool.shutdown(wait=False,cancel_futures=True)
    # For a provisional daily EMA, P > alpha*P + (1-alpha)*EMAprev iff P > EMAprev.
    result = score([[p>e for e in thresholds[s]] for s,(p,_) in found.items()],total)
    stamps = [t for _,t in found.values()]
    result.update(first=min(stamps),last=max(stamps))
    time.sleep(max(0,(end-now()).total_seconds()))
    return result


def run(clock):
    app = (ROOT/"current/app").resolve(strict=True)
    sys.path.insert(0,str(app))
    os.environ["TRINITY_CALENDAR_DIR"] = str(ROOT/"calendar")
    from trinity_sessions import session_day, previous
    if not session_day(clock.date()):
        return
    match = window(clock)
    day = clock.date().isoformat()
    if match:
        label,end = match
        if (end-clock).total_seconds() < 500:
            # A late timer tick cannot cover the universe at the planned rate.
            return
        target = previous(clock.date())
    elif (clock.hour,clock.minute)>=(15,45):
        label,target = "close",day
    else:
        return
    out = STORE/(day+"_"+label.replace(":","")+".json")
    if out.exists():
        return
    import pandas as pd
    from eligible_breadth import read_eligible,calculate
    # Copy one consistent view while the existing refresh is idle.
    with (ROOT/"release.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        if app != (ROOT/"current/app").resolve():
            raise ValueError("Active slot changed")
        names,asof = read_eligible(app/"eligibility_data.js")
        if asof > target:
            raise ValueError("Future eligibility")
        cache = pd.read_pickle(app/"prices_hlc.pkl")
    thresholds,total,base = prepare(cache,names,target,clock)
    if match:
        result = collect(thresholds,total,end)
        prev = base["score"]
    else:
        result = base
        prior = previous(clock.date())
        rows = calculate(cache["close"],names)
        prev = rows.get(prior,[None])[0]
    result.update(day=day,slot=label,previous=prev,eligible=len(names),asof=asof,
                  published=now().isoformat(timespec="seconds"))
    write(out, encode(result))
    print("Saved",day,label,result["score"],result["count"],"/",total,flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    with (STORE/"worker.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            run(now())
        except (BlockingIOError,ValueError,FileNotFoundError) as exc:
            print("Breadth pending:",exc,flush=True)
        finally:
            try:
                publish()
            except BlockingIOError:
                print("Release busy. Publication deferred to next tick.")

