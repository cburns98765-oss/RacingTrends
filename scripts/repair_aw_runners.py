"""Recover verified AW runner form for one date without creating past picks.
Usage: python -m scripts.repair_aw_runners YYYY-MM-DD results_*.csv
"""
import argparse
import gzip
import json
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from trends import importers as I, tracker as T, util as U, shortlist

def key(row):
    return U.course_name_key(row["course"]), row["off"][:5]

def repair(day, paths):
    history = [r for r in I.read_history("data/history/races.csv.gz") if r["date"] == day]
    expected = {key(r): r for r in history if r["type"] == "flat" and r["surface"] == "aw"}
    if not expected:
        raise ValueError("No verified AW history for " + day)
    groups = defaultdict(list)
    for row in I._rows(paths, set()):
        if row.get("date") == day:
            groups[key(row)].append(row)
    # Do not save partial or misjoined race results.
    for k, ref in {key(r): r for r in history}.items():
        rows = groups[k]
        active = [r for r in rows if str(r.get("pos", "")).strip().upper() not in ("", "NR", "WD", "N/R", "NON RUNNER", "VOID")]
        names = [U.norm_name(r["horse"]) for r in active]
        if (len(active) != U.to_int(ref["ran"]) or len(set(names)) != len(names)
                or (k in expected and any(U.race_type(r.get("type"), r.get("race_name")) != "flat" for r in active))
                or U.norm_name(ref["win_horse"]) not in [U.norm_name(r["horse"]) for r in active if r["pos"].rstrip("=") == "1"]):
            raise ValueError("Incomplete or inconsistent result: " + str(k))
    rows = [r for k in expected for r in groups[k]]
    # Write only the matched AW races; older prospective tracker entries are untouched.
    import csv
    with TemporaryDirectory() as tmp:
        p=Path(tmp)/"aw.csv"
        fields=sorted(set().union(*(r.keys() for r in rows)))
        with p.open("w",newline="",encoding="utf-8") as f:
            out=csv.DictWriter(f,fieldnames=fields)
            out.writeheader()
            out.writerows(rows)
        with gzip.open(T.FORM,"rt") as f:
            form=json.load(f)
        T.ingest([p],form,{})
        # All archived races for the day were verified. Record all observed starts,
        # not only AW: a partial daily file would suppress the jump-card fallback.
        shortlist.record(paths,Path("docs/data/cards"))
        T.save_form(form)
    print(f"{day}: verified {len(expected)} AW races, {len(rows)} runner rows")

if __name__ == "__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("day")
    ap.add_argument("files",nargs="+")
    args=ap.parse_args()
    repair(args.day,args.files)
