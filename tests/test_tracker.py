import unittest
from datetime import datetime,timedelta
from unittest.mock import patch
from trends import tracker as t


class TrackerTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,19,10,tzinfo=t.UK)
        self.x=dict(horse="Example",age=4,days=7,**{"or":65})
        self.r=dict(date="2026-12-19",race_id="r",off="15:05",course="Wolverhampton (AW)",
                    type="flat",surface="aw",dist_f=12,runners=[self.x])
        self.f=[["2026-12-12",65],["2026-12-12",4],[2691]]
        self.doc=dict(date=self.r["date"],generated="1",meetings=[dict(races=[self.r])])
        self.v=dict(horse="Example",status="Match")
        self.short=dict(generated="1",races={"r":dict(field=[self.v])})
        self.entries={}

    def scan(self):
        return t.scan(self.doc,self.short,{"example2022":self.f},self.now,self.entries)

    def test_trip(self):
        for gap in (-31,-30,0,30,31):
            self.f[2]=[2691+gap]
            codes,_=t.assess(self.r,self.x,self.f)
            self.assertIn("B",codes)
            self.assertEqual("A" in codes,abs(gap)<=30)
        self.r["dist_f"]=9.5
        self.assertFalse(t.assess(self.r,self.x,self.f)[0])

    def test_first_record(self):
        self.scan()
        self.now+=timedelta(hours=1)
        self.f[0][1]=66
        self.scan()
        self.assertEqual(len(self.entries),1)
        item=next(iter(self.entries.values()))
        self.assertEqual(set(item["codes"]),{"A","B"})
        self.assertIn("T10:",item["recorded"])

    def test_time(self):
        self.now-=timedelta(days=1)
        self.assertEqual(len(self.scan()["preview"]),1)
        self.now+=timedelta(days=1,hours=5,minutes=5)
        self.scan()
        self.assertFalse(self.entries)

    def test_no_near_or_results(self):
        self.v["status"]="Near"
        self.scan()
        self.v["status"]="Match"
        self.doc["results"]={"r":{}}
        self.scan()
        self.assertFalse(self.entries)

    def test_hurdle(self):
        self.r.update(type="hurdle",surface="turf",**{"class":4})
        self.assertEqual(list(t.assess(self.r,self.x,self.f)[0]),["C"])
        self.r["class"]=5
        self.assertFalse(t.assess(self.r,self.x,self.f)[0])

    def test_stale(self):
        self.x["days"]=3
        self.assertEqual(list(t.assess(self.r,self.x,self.f)[0]),["B"])

    def test_dead_heat_and_price(self):
        self.scan()
        item=next(iter(self.entries.values()))
        row=dict(date=self.r['date'],course="Wolverhampton (AW)",race_id="r",pos="1",age=4,
                 type="Flat",dist_f=12,horse="Example",ofr=65)
        form={}
        with patch.object(t.importers,"_rows",return_value=[row,dict(row,horse="Other")]):
            t.ingest([],form,self.entries)
        self.assertEqual(form['example2022'][2],[2691])
        self.assertEqual(item["division"],2)
        for win in (False,True):
            with patch.object(t,"quotes",return_value=[("wolverhampton","example",8,win)]):
                t.settle(self.entries,self.now+timedelta(days=1))
            self.assertEqual("bsp" in item,win)

    def test_nonrunner(self):
        self.scan()
        with patch.object(t.importers,"_rows",return_value=[dict(date=self.r['date'],course='Wolverhampton',horse='Example',pos='NR')]):
            t.ingest([],{},self.entries)
        self.assertEqual(next(iter(self.entries.values()))["status"],"Void")
