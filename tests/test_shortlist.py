import tempfile
import unittest
from pathlib import Path

from trends.shortlist import Archive, assess, profile, record, age_band, ceiling


def row(age):
    return dict(age=age, mark=54, field=[3,4,5,6,7], runs=2, days=14, last=3)


class SelectionTests(unittest.TestCase):
    def test_minimum_and_ties(self):
        self.assertIn("reason", profile([row(5)]*2, True))
        self.assertIn("reason", profile(list(map(row,[3,5,7])), True))
        self.assertEqual(profile(list(map(row,[5,6]*3)), True)["ages"], [5,6])
        self.assertIn("reason", profile([row(5)]*19))

    def test_representation(self):
        races = [dict(row(a), field=[5,5,5,5,4]) for a in [5,5,4]]
        self.assertIn("outperform", profile(races, True)["reason"])

    def test_rating_exception(self):
        p = profile([row(5)]*3,True)
        v = dict(row(5), estimated=False)
        self.assertEqual(assess(p,v),"Match")
        for mark in (51,57):
            self.assertEqual(assess(p,dict(v,mark=mark)),"Near")
        for change in (dict(mark=58),dict(days=20),dict(last=None),dict(runs=1),dict(estimated=True)):
            self.assertNotIn(assess(p,{**v,"mark":57,**change}), ("Near","Match"))

    def test_conditions(self):
        self.assertEqual(age_band("4YO plus"), age_band("4yo+"))
        self.assertEqual(ceiling("0-55"),55)

    def test_last_win_and_activity_cutoff(self):
        with tempfile.TemporaryDirectory() as t:
            cards = Path(t)/"cards"
            path = Path(t)/"results.csv"
            path.write_text("date,horse,pos,comment\n2026-12-01,Example Test,1,led\n2026-12-03,Example Test,NR,\n")
            record([str(path)],cards)
            history = [dict(hcap=1,date=d,win_or=o,type=k,win_horse="Example Test",race_id="test",surface=s)
                       for d,o,k,s in [("2026-11-01",61,"flat","aw"),("2026-12-01",60,"flat","turf"),
                                       ("2026-12-02",89,"chase","turf"),("2026-12-15",52,"flat","aw")]]
            a=Archive(history,cards)
            v=a.runner({"horse":"Example Test","or":53,"form":"21"},{"date":"2026-12-15","type":"flat"})
            self.assertEqual((v["change"],v["runs"],v["days"],v["styles"]),(-7,1,14,"F"))
