"""Independent arithmetic and integration checks, with synthetic market data only."""
import unittest
from unittest.mock import patch
from pathlib import Path
import tempfile
import copy
import json
import math
import random
import pandas as pd
import trinity_v2_feed as feed


def candidate(symbol,sector,parts,tier="ready",early=False):
    a,b,c,d,macro=parts
    return dict(symbol=symbol,sector=sector,state=tier,earlyPlan=early,rs=a,
                reason=dict(score=50,parts=dict(rs=a*.25,peers=b*.30,respect=c*.25,stability=d*.20,macro=macro)))


class Rules(unittest.TestCase):
    def test_ranking(self):
        rnd=random.Random(71)
        tiers=["ready","emerging","watch","emerging","independent"]
        inputs,expected=[],[]
        for i in range(250):
            a,b,c,d=[rnd.randrange(0,101) for _ in range(4)]
            macro=rnd.randint(-5,5)
            s=f"S{i:04}"
            inputs.append(candidate(s,str(i%12),(a,b,c,d,macro),tiers[i%5],i%5==1))
            expected.append((i%5,-max(0,min(100,(40*a+25*b+20*c+15*d)/100+macro)),-a,s))
        old=copy.deepcopy(inputs)
        actual=feed.ranked(inputs)
        self.assertEqual(old,inputs)
        # The engine ranks full-precision floating point results. Verify
        # independent decimal order up to numerical ties and every score.
        oracle={x[-1]:x for x in expected}
        self.assertEqual(set(oracle),{r["symbol"] for r in actual})
        for x,r in zip(sorted(expected),actual):
            self.assertEqual(x[:2],oracle[r["symbol"]][:2])
            self.assertAlmostEqual(r["priority"],-x[1],places=12)
        full=sorted(actual,key=lambda r:(oracle[r["symbol"]][0],-r["priority"],-r["reason"]["score"],-r["rs"],r["symbol"]))
        self.assertEqual(full,actual)
        tie=[candidate(s,s,(80,70,65,60,0)) for s in ["C","B","A"]]
        tie[0]["reason"]["score"]=80
        self.assertEqual([r["symbol"] for r in feed.ranked(tie)],["C","A","B"])

    def test_inception_and_execution(self):
        days=["2026-12-14","2026-12-15","2026-12-16","2026-12-17","2026-12-18","2026-12-21"]
        seq=[[100,99,90],[100,99,90],[107.5,105,102],[103,105,102],[101,104,102],[95,101,96]]
        records={d:dict(ranked=[dict(symbol="A",sector="X")],marks={"A":p}) for d,p in zip(days,seq)}
        rows,issue=feed.replay(records,days)
        self.assertFalse(issue)
        self.assertEqual([r[2] for r in rows],[[],["A"],["A"],["A"],["A"],[]])
        self.assertEqual(rows[0][1],100)
        self.assertAlmostEqual(rows[1][1],100*1.06**(1/365.2425)-100/3+100/3*.9975/1.0025)
        self.assertAlmostEqual(rows[-1][1],rows[-2][3]*1.06**(3/365.2425)+100/3*.95*.9975/1.0025)
        del records[days[2]]
        rows,issue=feed.replay(records,days)
        self.assertEqual(len(rows),2)
        self.assertIn("missing",issue)

    def test_sector_and_new_entry_sizing(self):
        days=pd.bdate_range("2026-12-14",periods=4).strftime("%Y-%m-%d").tolist()
        names=["A","B","C","D","E"]
        records={d:dict(ranked=[dict(symbol=s,sector=t) for s,t in zip(names,"XXYZW")],
                    marks={s:[100,95,90] for s in names}) for d in days}
        rows,issue=feed.replay(records,days)
        self.assertFalse(issue)
        self.assertEqual(rows[1][2],["A","C","D"])
        self.assertAlmostEqual(rows[1][3],100*1.06**(1/365.2425)-100)

    def test_archive_and_prelaunch(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            with patch.multiple(feed,ROOT=root,ARCHIVE=root/"sealed",OUT=root/"out",PERF=root/"perf"):
                idx=pd.bdate_range(end="2026-12-14",periods=50)
                c=pd.DataFrame({"A":[100.]*50},index=idx)
                cache=dict(close=c,high=c+1,low=c-1)
                panel=dict(version=1,verified=True,date="2026-12-11",prices={"A":dict(fresh=True,close=100,ema20=100)},
                           ranked=[candidate("A","X",(80,80,80,80,0))])
                self.assertTrue(feed.update(cache,panel)["prelaunch"])
                self.assertFalse(feed.ARCHIVE.exists())
                panel["date"]="2026-12-14"
                self.assertFalse(feed.update(cache,panel)["prelaunch"])
                sealed=feed.read_records()
                self.assertEqual(list(sealed),[panel["date"]])
                panel["prices"]["A"]["close"]=110
                self.assertTrue(feed.update(cache,panel)["retained"])
                self.assertEqual(feed.read_records(),sealed)
                self.assertFalse(json.loads(feed.PERF.read_text().split("=",1)[1].rstrip(";"))["complete"])

    def test_periods(self):
        rows=[["2026-12-14",100],["2026-12-15",90],["2026-12-16",96],["2026-12-17",99]]
        metrics=feed.metrics(rows)
        self.assertAlmostEqual(metrics["1d"],3.125)
        self.assertAlmostEqual(metrics["3d"],-1)
        self.assertIsNone(metrics["1w"])
