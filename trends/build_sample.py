"""Compile derived handicap statistics from annual Duo pairs, oldest first.
python -m trends.build_sample path/to/201*_Main.csv path/to/202*_Main.csv
"""
import csv
import gzip
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from . import util as U
from .style import run_style

ROOT = Path(__file__).resolve().parents[1] / "data" / "form"


def rows(path):
    with open(path, encoding="cp1252", errors="replace", newline="") as f:
        yield from csv.DictReader(f)


def build(paths, callback=None):
    starts = defaultdict(list)
    sample = {}
    for path in sorted(paths, key=lambda p: Path(p).name):
        races = {r["Id"]: r for r in rows(path) if r.get("Date", "").strip()}
        fields = defaultdict(list)
        for v in rows(str(path).replace("_Main.csv", "_Details.csv")):
            fields[v["MainID"]].append((U.norm_name(v["HorseName"]), U.to_int(v["FPos"]),
                U.to_int(v["Age"]), run_style(v["Comments"]) == "F", v["HorseName"], v["Or"]))
        def day(r):
            return datetime.strptime(r["Date"].strip(), "%d-%b-%y").date()
        for r in sorted(races.values(), key=day):
            d = day(r)
            field = fields[r["Id"]]
            winner = next((v for v in field if v[1] == 1), None)
            if not winner:
                continue
            if callback:
                callback(r, d, winner)
            if U.is_handicap(r["RaceDesc"]) and all(v[2] for v in field):
                prev = starts[winner[0]]
                gap = (d - prev[-1][0]).days if prev else None
                runs = sum(0 < (d - a).days <= 60 for a, _ in prev)
                sample["rfb"+r["Id"]] = [r["Age"].strip(), sorted(v[2] for v in field),
                    runs, gap, prev[-1][1] if prev else None, sum(v[3] for v in field), int(winner[3]),
                    max(U.to_int(v[5]) or 0 for v in field)]
            for h, pos, *_ in field:
                starts[h].append((d, pos))
    recent = {h: [a.isoformat() for a, _ in v if (d-a).days < 60]
              for h, v in starts.items() if (d-v[-1][0]).days < 60}
    ROOT.mkdir(exist_ok=True, parents=True)
    with gzip.open(ROOT / "sample.json.gz", "wt") as f:
        json.dump([sample, recent], f, separators=(",", ":"))
    print(d, len(sample), len(recent))


if __name__ == "__main__":
    build(sys.argv[1:])
