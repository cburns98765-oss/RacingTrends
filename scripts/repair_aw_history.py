"""Repair the daily archive using saved racecards and verified starters.
Only winner / placed names from results and recorded starts are used.
Does not regenerate past paper selections or touch the independent RFB archive.
Run from repo root: python -m scripts.repair_aw_history
"""
import gzip
import json
from collections import Counter
from pathlib import Path

from trends import importers as I, tracker as T, util as U

HISTORY = Path("data/history/races.csv.gz")
CARDS = Path("docs/data/cards")
STARTS = Path("docs/data/starts")

def main():
    rows = I.read_history(HISTORY)
    indexes = {}
    with gzip.open(T.FORM, "rt") as f:
        form = json.load(f)
    counts = Counter()
    dates = {}
    for row in sorted(rows, key=lambda x: (x["date"], x["off"])):
        if not I.fix_aw_type(row, indexes, CARDS):
            continue
        counts["races"] += 1
        day = row["date"]
        key = U.course_name_key(row["course"]), row["off"][:5]
        card = indexes[day][key]
        # The compact winner row is a result record, not a declaration.
        win = U.norm_name(row["win_horse"])
        age = U.to_int(row["win_age"])
        distance = U.to_float(row["dist_f"]) or 0
        if win and age:
            T.store_form(form, day, "flat", row["win_horse"], age, U.to_int(row["win_or"]),
                         T.yards(dict(course=row["course"], dist_f=distance)))
            counts["winners"] += 1
        if day not in dates:
            p = STARTS / (day + ".json")
            dates[day] = json.loads(p.read_text()) if p.exists() else {}
        # Recorded starters are retained by shortlist.record. The named second and
        # third are also confirmed starters even before the starts archive began.
        placed = {U.norm_name(row.get(k)) for k in ("second", "third")} - {""}
        for runner in card["runners"]:
            name = runner["horse"]
            norm = U.norm_name(name)
            if not norm or norm == win or not runner.get("age"):
                continue
            if norm in dates[day] or norm in placed:
                mark = runner.get("base_or") or runner.get("or")
                T.store_form(form, day, "flat", name, runner["age"], mark)
                counts["other_verified_starters"] += 1
            else:
                counts["unverified_card_declarations"] += 1
    if counts["races"]:
        I.write_history(HISTORY, rows)
        T.save_form(form)
    print(dict(counts))

if __name__ == "__main__":
    main()
