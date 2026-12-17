"""Price-independent shortlist. Keep the original score and its results independent."""
import gzip
import json
import re
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path
from statistics import median

from . import importers, util as U
from .style import run_style

SAMPLE = Path(__file__).resolve().parents[1] / "data/form/sample.json.gz"


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, separators=(",", ":")), encoding="utf8")


def record(paths, cards):
    """Retain observed starts from result files before the daily job clears them."""
    folder = Path(cards).parent / "starts"
    days = defaultdict(dict)
    for v in importers._rows(paths, set()):
        d = U.pick(v, "date")
        horse = U.norm_name(U.pick(v, "horse", "horse_name", "name", default=""))
        pos = str(U.pick(v, "pos", "position", default="")).upper()
        if horse and re.fullmatch(r"\d{4}-\d\d-\d\d", str(d)) and pos not in ("", "NR", "WD", "N/R", "NON RUNNER"):
            days[d][horse] = run_style(U.pick(v, "comment", "comments")) or "-"
    for d, data in days.items():
        p = folder / (d + ".json")
        save(p, {**(json.loads(p.read_text()) if p.exists() else {}), **data})
    if days:
        for p in folder.glob("????-??-??.json"):
            if p.stem < (U.parse_date(max(days)) - timedelta(days=90)).isoformat():
                p.unlink()


def age_band(value):
    s = str(value or "").lower().replace("yo", "").replace(" ", "").replace("plus", "+").replace("only", "")
    return s.replace("–", "-").replace("to", "-")


def ceiling(value):
    nums = re.findall(r"\d+", str(value or ""))
    return int(nums[-1]) if nums else None


def title(s):
    return U.norm_name(re.sub(r"\((?:div(?:ision)? [ivx0-9]+|gbb race)\)|\bstakes\b", "", s.lower()))


def bounds(values):
    """Densest six-mark band, breaking ties towards the median."""
    if not values:
        return []
    mid = median(values)
    bands = [(sum(lo <= x <= lo+5 for x in values), -abs(lo+2.5-mid), -lo) for lo in set(values)]
    count, _, neg = max(bands)
    return [-neg, max(x for x in values if x <= 5-neg)] if count >= 2 and count*2 >= len(values) else []


def profile(rows, exact=False):
    n = len(rows)
    wins = Counter(r["age"] for r in rows)
    entries = Counter(a for r in rows for a in r["field"])
    total = sum(entries.values())
    ages = sorted(a for a in wins if wins[a] == max(wins.values()))
    stats = [[a, wins[a], entries[a], round(wins[a]*total/(entries[a]*n), 2)] for a in sorted(entries)]
    p = dict(n=n, total=total, stats=stats, ages=ages, band=[], rules={})
    if n < (3 if exact else 20):
        return dict(p, reason="Too few renewals" if exact else "Fewer than 20 comparable races")
    hits = sum(wins[a] for a in ages)
    if (len(ages) > 2 or wins[ages[0]] < 2 or
            hits/n < (2/3 if len(ages)==2 else .5 if exact else .35)):
        return dict(p, reason="No clear winning age")
    if any(wins[a]*total <= entries[a]*n for a in ages):
        return dict(p, reason="Age group did not outperform its share of runners")
    marks = [r["mark"] for r in rows if r["mark"]]
    p["band"] = bounds(marks) if len(marks)*4 >= n*3 else []
    if not p["band"]:
        return dict(p, reason="No consistent rating range")
    for k, options in [("runs", [(i,i) for i in range(6)] + [(1,3),(1,60)]),
                       ("days", [(1,7),(8,14),(15,28),(29,60),(61,90),(91,180),(1,14),(1,28),(1,60)]),
                       ("last", [(1,x) for x in (1,3,5,10)])]:
        for lo, hi in options:
            count = sum(r[k] is not None and lo <= r[k] <= hi for r in rows)
            if count/n >= 2/3:
                p["rules"][k] = [lo,hi,count]
                break
    if "runs" not in p["rules"] or "days" not in p["rules"]:
        return dict(p, reason="No consistent activity or rest pattern")
    return p


def assess(p, v):
    if p.get("reason"):
        return p["reason"]
    if not all(k in p["rules"] for k in ("runs","days","last")):
        return "Incomplete five-trend profile"
    if v["age"] not in p["ages"]:
        return "Age outside trend"
    if not v["mark"]:
        return "Unknown rating"
    lo, hi = p["band"]
    delta = max(0, lo-v["mark"], v["mark"]-hi)
    if delta > 3:
        return "Outside rating range"
    for k, (low, high, _) in p["rules"].items():
        if v[k] is None or not low <= v[k] <= high:
            return {"runs":"Runs in 60 days", "days":"Days since run", "last":"Last finish"}[k] + " mismatch or unknown"
    if delta and (v["estimated"] or "last" not in p["rules"]):
        return "Rating exception unconfirmed"
    return "Near" if delta else "Match"


def evidence(rows, renewal=False):
    rows=sorted(rows,key=lambda r:(r["date"],r["off"],r["id"]),reverse=True)
    result=profile(rows,renewal)
    result["history"]=[dict(date=r["date"],off=r["off"],name=r["title"],winner=r["winner"],
                            dist=r["dist"],limit=r["limit"]) for r in rows]
    if not result.get("reason") and "last" not in result["rules"]:
        result["reason"]="No consistent last-finish pattern"
    return result


def annual_rows(rows,when,race,limit,assumed):
    """One closest eligible race per previous anniversary, even across New Year."""
    if assumed or not race.get("class") or not limit:
        return []
    selected={}
    for r in rows:
        if (r["limit"]!=limit or r["kinds"]!=race.get("kinds",[])
                or abs(r["dist"]-race["dist_f"])>0.0001):
            continue
        d=U.parse_date(r["date"])
        for year in (d.year-1,d.year,d.year+1):
            if year>=when.year:
                continue
            try:
                anniversary=when.replace(year=year)
            except ValueError:
                anniversary=when.replace(year=year,day=28)
            gap=abs((d-anniversary).days)
            key=(gap,r["date"],r["off"],r["id"])
            if gap<=14 and (year not in selected or key<selected[year][0]):
                selected[year]=(key,r)
    return [r for _,r in selected.values()]


def rank_field(field,strict,wider,flat,led,bias,annual=None):
    levels=[("exact",strict),("annual",annual),("wider",wider)]
    source=next((k for k,p in levels if p and not p.get("reason")
                 and all(x in p["rules"] for x in ("runs","days","last"))),None)
    leaders = [v for v in field if v["styles"].count("F") >= 2]
    for v in field:
        v["exact"], v["wider"] = assess(strict,v), assess(wider,v)
        v["pace"] = bool(flat and len(leaders)==1 and v["styles"].count("F")>=3
                         and led>=30 and bias>=1.25)
        if annual is not None:
            v["annual"]=assess(annual,v)
        status = v[source] if source else "Pass"
        v["status"] = status if status in ("Match","Near") else "Watch" if v["pace"] else "Pass"
    field.sort(key=lambda v: (["Match","Near","Watch","Pass"].index(v["status"]),
                              not v["pace"], v["last"] or 99, v["horse"]))


    return source


class Archive:
    def __init__(self, history, cards):
        self.folder = Path(cards).parent
        self.groups = defaultdict(list)
        self.marks = defaultdict(list)
        self.starts = defaultdict(dict)
        if not SAMPLE.exists():
            return
        with gzip.open(SAMPLE, "rt") as f:
            sample, recent = json.load(f)
        for h, dates in recent.items():
            self.starts[h].update(dict.fromkeys(dates, ""))
        for r in history:
            if str(r.get("hcap")) not in ("1","True"):
                continue
            d = r["date"]
            kind = r["type"]
            age = U.to_int(r.get("win_age"))
            mark = U.to_int(r.get("win_or"))
            self.marks[U.norm_name(r["win_horse"]),kind].append((d,mark))
            info = sample.get(r["race_id"])
            if not info or not age or age not in info[1] or not r.get("dist_f"):
                continue
            restriction, field, runs, gap, finish, led, front, top = info
            course = U.course_name_key(r["course"])
            surface = "aw" if course in ("wolverhampton","chelmsford","dundalk") else r["surface"]
            self.groups[course,kind,surface,U.to_int(r["class"])].append(dict(
                date=d, dist=float(r["dist_f"]), name=title(r["race_name"]), age=age,
                id=r["race_id"], off=str(r.get("off") or ""), title=r["race_name"], winner=r["win_horse"],
                mark=mark, field=field, runs=runs, days=gap, last=finish, led=led, front=front,
                restriction=age_band(restriction), limit=ceiling(r.get("rating_band")),
                top=top, kinds=U.kinds(r["race_name"])))
        for path in (self.folder/"starts").glob("????-??-??.json"):
            for h, style in json.loads(path.read_text()).items():
                self.starts[h][path.stem] = style
        observed = {path.stem for path in (self.folder/"starts").glob("????-??-??.json")}
        for path in Path(cards).glob("????-??-??.json"):
            if path.stem in observed:
                continue
            doc = json.loads(path.read_text())
            for m in doc["meetings"]:
                for r in m["races"]:
                    for x in r["runners"]:
                        self.starts[U.norm_name(x["horse"])].setdefault(path.stem, "?")

    def runner(self, x, race):
        h = U.norm_name(x["horse"])
        date = race["date"]
        prev = sorted(((U.parse_date(date)-U.parse_date(d)).days, s)
                      for d,s in self.starts[h].items() if d < date)
        days = x.get("days") or (prev[0][0] if prev else None)
        if days and not 0 < days < 10000:
            days = None
        recent = {a:s for a,s in prev if a <= 60 and (not days or a >= days)}
        if days and days <= 60:
            recent.setdefault(days, "")
        form = re.sub("[^A-Z0-9]", "", (x.get("form") or "").upper())
        last = int(form[-1]) if form and form[-1] in "123456789" else None
        mark = x.get("or")
        old = max(((d,o) for d,o in self.marks[h,race["type"]] if d < date),
                  key=lambda z:z[0], default=("",None))[1]
        styles = "".join(s for a,s in prev if s and s!="?") + (x.get("profile") or {}).get("recent","")
        return dict(horse=x["horse"], age=x.get("age"), mark=mark, days=days, last=last,
                    runs=len(recent) if days else None, estimated="?" in recent.values(),
                    old=old, change=mark-old if mark and old else None, styles=styles[:4])

    def analyse(self, race):
        if not race["hcap"] or not race["runners"] or not race.get("dist_f"):
            return None
        field = [self.runner(x,race) for x in race["runners"]]
        flat = race["type"]=="flat"
        restriction = age_band(race.get("age_band"))
        limit = ceiling(race.get("rating_band"))
        assumed = not restriction or not limit
        if not restriction:
            ages = {x["age"] for x in field if x["age"]}
            restriction = str(min(ages))+("+" if len(ages)>1 else "") if ages else ""
        top = max(x["mark"] or 0 for x in field)
        if not limit:
            limit = 5*((top+4)//5) if top else None
        key = (U.course_name_key(race["course"]), race["type"], race["surface"], race.get("class"))
        rows = [r for r in self.groups[key] if r["date"] < race["date"]
                and abs(r["dist"]-race["dist_f"]) <= (.401 if flat else 1.001)
                and r["restriction"] == restriction and restriction
                and limit and (r["limit"] == limit or (
                    race.get("region") in ("ire","ie") and not r["limit"] and r["top"] and top and abs(r["top"]-top) <= 3))]
        name = title(race["race_name"])
        when = U.parse_date(race["date"])
        exact = {}
        for r in rows:
            d = U.parse_date(r["date"])
            gap = U.doy_gap(d,when)
            if r["kinds"] == race.get("kinds",[]) and d.year < when.year and name == r["name"] and len(name)>12 and gap<=30:
                if d.year not in exact or gap < exact[d.year][0]:
                    exact[d.year] = (gap,r)
        strict = evidence([r for _,r in exact.values()],True)
        annual = evidence(annual_rows(rows,when,race,limit,assumed),True)
        if assumed or not race.get("class"):
            annual["reason"]="Missing confirmed race conditions"
        wider = evidence(rows)
        led = sum(r["led"] for r in rows)
        front = sum(r["front"] for r in rows)
        bias = round(front*wider["total"]/(led*len(rows)),2) if led else None
        source=rank_field(field,strict,wider,flat,led,bias,annual)
        return dict(source=source, annual=annual, exact=strict, wider=wider, restriction=restriction, limit=limit,
                    assumed=assumed, proxy=sum(not r["limit"] for r in rows), bias=bias if flat else None, led=led, front=front, field=field)

    def publish(self, doc):
        data = {r["race_id"]: self.analyse(r) for m in doc["meetings"] for r in m["races"]}
        for path in (self.folder/"shortlists").glob("????-??-??.json"):
            if path.stem < (U.parse_date(doc["date"]) - timedelta(days=60)).isoformat():
                path.unlink()
        save(self.folder/"shortlists"/(doc["date"]+".json"), dict(generated=doc["generated"], races=data))
