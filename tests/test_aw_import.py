import csv
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from trends import importers as I, tracker as T

class AWImportTests(unittest.TestCase):
    def test_daily_raw_and_tracker_share_correction(self):
        with tempfile.TemporaryDirectory() as tmp:
            cards = Path(tmp)/"data"/"cards"
            cards.mkdir(parents=True)
            p=cards/"2026-12-21.json"
            race=dict(course="Wolverhampton (AW)",off="16:30",type="flat",surface="aw")
            p.write_text(json.dumps(dict(meetings=[dict(races=[race])])))
            row=dict(date="2026-12-21",course="Wolverhampton (AW)",off="16:30",
                     type="NH Flat",surface="AW",race_name="Handicap",horse="Example",
                     age=4,pos="1",dist_f=12,**{"or":65})
            raw=Path(tmp)/"results.csv"
            with raw.open("w") as f:
                w=csv.DictWriter(f,fieldnames=row);w.writeheader();w.writerow(row)
            with patch.dict(os.environ,{"RT_SITE":tmp}):
                self.assertEqual(I.results_csv_to_races([raw])[0]["type"],"flat")
                form={}
                T.ingest([raw],form,{})
                self.assertEqual(form["example2022"][0],["2026-12-21",65])
            self.assertFalse(I.fix_aw_type(dict(row,race_name="National Hunt Flat"),{},cards))
            self.assertFalse(I.fix_aw_type(dict(row,off="17:30"),{},cards))
            p.write_text(json.dumps(dict(meetings=[dict(races=[race,race])])))
            self.assertFalse(I.fix_aw_type(dict(row),{},cards))
            p.write_text(json.dumps(dict(meetings=[dict(races=[dict(race,type="nhf")])])))
            self.assertFalse(I.fix_aw_type(dict(row),{},cards))
