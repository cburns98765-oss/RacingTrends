"""Prospective log. Only today's unstarted races can add permanent entries."""
import csv
import gzip
import io
import json
import math
import sys
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from . import util as U, importers, bsp

DATA = Path("docs/data")
FORM = Path("data/history/tracker.json.gz")
LOG = DATA / "tracker.json"
UK = ZoneInfo("Europe/London")
# Most frequent archived yardage per rounded course trip, 2025–26.
TRIPS = json.loads(Path(__file__).with_name("tracker_trips.json").read_text())


def identity(day, name, age):
    return U.norm_name(name) + str(int(day[:4])-int(age))


def yards(r):
    raw = round(220*(r.get("dist_f") or 0))
    return TRIPS.get(U.course_name_key(r["course"])+str(raw), raw) if raw%110 == 0 else raw


def store_form(form, day, kind, name, age, value, won_yards=0):
    if not age or kind not in ("flat","hurdle"):
        return
    k = identity(day,name,age)
    f = form.setdefault(k,[None,None,[]])
    i = int(kind=="hurdle")
    if not f[i] or f[i][0]<=day:
        f[i] = [day,value]
    if won_yards and won_yards not in f[2]:
        f[2].append(won_yards)


def save_form(form):
    tmp = FORM.with_suffix(".tmp")
    with gzip.open(tmp,"wt") as fp:
        json.dump(form,fp,separators=(",",":"))
    tmp.replace(FORM)


def assess(r,x,f):
    day = r["date"]
    course = U.course_name_key(r["course"])
    aw = r["type"]=="flat" and r["surface"]=="aw"
    trip = yards(r)
    codes = {}
    if aw and course=="wolverhampton" and abs(trip-2691)<=30:
        codes["B"] = "Wolverhampton · 1m 4f 51y"
    prev = f[0 if aw else 1]
    if not prev or prev[0]>=day or not prev[1]:
        return codes, "Previous rating or class unavailable"
    if x.get("days") and (U.parse_date(day)-U.parse_date(prev[0])).days>x["days"]:
        return codes, "More recent run needs checking"
    if aw:
        mark = x.get("base_or") or x.get("or")
        if mark!=prev[1]:
            return codes, "Rating changed or unavailable"
        if not trip or not any(abs(trip-y)<=30 for y in f[2]):
            return codes, "No recorded AW win within 30 yards"
        codes["A"] = f"OR {mark} unchanged · previous AW distance winner"
    elif r["type"]=="hurdle" and r.get("class")==prev[1]:
        codes["C"] = f"Class {prev[1]} again over hurdles"
    return codes, "Class changed or unavailable"


def scan(doc,short,form,now,entries):
    day = doc["date"]
    today = now.date().isoformat()
    if day not in (today,(now.date()+timedelta(days=1)).isoformat()) or doc["generated"]!=short["generated"]:
        return None
    report = dict(date=day,checked=0,preview=[],excluded=[])
    for m in doc["meetings"]:
        for r in m["races"]:
            rid = r["race_id"]
            z = short["races"].get(rid)
            if not z or r["date"]!=day or not (r["type"]=="hurdle" or (r["type"]=="flat" and r["surface"]=="aw")):
                continue
            if not r.get("off") or rid in doc.get("results",{}) or (day==today and r["off"]<=now.strftime("%H:%M")):
                continue
            active = {x["horse"]:x for x in r["runners"]}
            for v in z["field"]:
                h = v["horse"]
                if v["status"]!="Match" or h not in active:
                    continue
                x = active[h]
                report["checked"]+=1
                f = form.get(identity(day,h,x["age"])) if x.get("age") else None
                codes,reason = assess(r,x,f or [None,None,[]])
                item = dict(date=day,off=r["off"],course=r["course"],horse=h,race=rid,region=r.get("region","gb"))
                key = day+"|"+U.course_name_key(r["course"])+"|"+U.norm_name(h)
                if not codes:
                    if key not in entries:
                        report["excluded"].append(dict(item,reason=reason))
                elif day!=today:
                    report["preview"].append(dict(item,codes=codes))
                else:
                    entries.setdefault(key,dict(item,codes=codes,recorded=now.isoformat(timespec="seconds"),status="Pending"))
    return report


def ingest(paths,form,entries):
    races = defaultdict(dict)
    for row in importers._rows(paths,set()):
        day = U.parse_date(U.pick(row,"date")).isoformat()
        course = U.pick(row,"course","course_name")
        name = U.pick(row,"horse","horse_name")
        pos = str(U.pick(row,"pos","position",default="")).strip().upper().rstrip("=")
        if not course or not name or not pos:
            continue
        rid = U.pick(row,"race_id","off","off_time")
        races[day,U.course_name_key(course),rid][U.norm_name(name)] = (pos,row)
    for (day,course,rid),field in sorted(races.items(),key=lambda x:x[0][0]):
        winners = sum(p=="1" for p,_ in field.values())
        for h,(pos,row) in field.items():
            entry = entries.get(day+"|"+course+"|"+h)
            if pos in ("NR","WD","N/R","NON RUNNER","VOID"):
                if entry:
                    entry.update(status="Void")
                continue
            if not winners:
                continue
            kind = U.race_type(U.pick(row,"type","race_type"),U.pick(row,"race_name","race",default=""))
            value = U.race_class(U.pick(row,"class")) if kind=="hurdle" else U.to_int(U.pick(row,"or","ofr","official_rating"))
            trip = U.dist_furlongs(U.pick(row,"dist_f"),U.pick(row,"dist","distance")) or 0
            aw = U.surface(U.pick(row,"surface"),U.pick(row,"course"),U.pick(row,"going"))=="aw"
            store_form(form,day,kind,h,U.to_int(U.pick(row,"age")),value,
                       yards(dict(course=course,dist_f=trip)) if kind=="flat" and aw and pos=="1" else 0)
            if entry:
                entry.update(status="Won" if pos=="1" else "Lost",division=winners)


def quotes(day,region):
    code = "ire" if region in ("ire","ie") else "uk"
    for delta in (1,0):
        stamp = (U.parse_date(day)+timedelta(days=delta)).strftime("%d%m%Y")
        url = f"https://promo.betfair.com/betfairsp/prices/dwbfprices{code}win{stamp}.csv"
        try:
            with urllib.request.urlopen(url,timeout=8) as resp:
                reader = csv.DictReader(io.StringIO(resp.read().decode("utf-8-sig",errors="replace")))
                for raw in reader:
                    row = {k.lower():v for k,v in raw.items() if k}
                    if not row.get("event_dt","").startswith(U.parse_date(day).strftime("%d-%m-%Y")):
                        continue
                    price = U.to_float(row.get("bsp"))
                    if price and math.isfinite(price) and price>1:
                        yield U.course_name_key(bsp.course_from_menu(row["menu_hint"])),U.norm_name(row["selection_name"]),price,float(row["win_lose"])>0
        except (OSError,ValueError,KeyError) as exc:
            print("BSP unavailable",stamp,exc)


def settle(entries,now):
    groups = defaultdict(list)
    for e in entries.values():
        age = (now.date()-U.parse_date(e["date"])).days
        if e["status"]!="Void" and not e.get("bsp") and 0<=age<=30 and (age or e["off"]<now.strftime("%H:%M")):
            groups[e["date"],e["region"]].append(e)
    for (day,region),items in groups.items():
        prices = defaultdict(set)
        for c,h,price,won in quotes(day,region):
            prices[c,h].add((price,won))
        for e in items:
            found = prices[U.course_name_key(e["course"]),U.norm_name(e["horse"])]
            if len(found)!=1 or e["status"] not in ("Won","Lost"):
                continue
            price,won = next(iter(found))
            if won==(e["status"]=="Won"):
                e["bsp"] = price


def main(paths):
    now = datetime.now(UK)
    log = json.loads(LOG.read_text()) if LOG.exists() else dict(start=str(now.date()),entries={})
    entries = log["entries"]
    with gzip.open(FORM,"rt") as fp:
        form = json.load(fp)
    if paths:
        ingest(paths,form,entries)
        save_form(form)
    else:
        reports = []
        for offset in (0,1):
            day = str(now.date()+timedelta(days=offset))
            card,short = [DATA/k/(day+".json") for k in ("cards","shortlists")]
            if not card.exists() or not short.exists():
                continue
            doc = json.loads(card.read_text())
            for m in doc["meetings"]:
                for r in m["races"]:
                    for h in r.get("withdrawn",[]):
                        e = entries.get(day+"|"+U.course_name_key(r["course"])+"|"+U.norm_name(h))
                        if e and e["status"]=="Pending":
                            e["status"]="Void"
            report = scan(doc,json.loads(short.read_text()),form,now,entries)
            if report:
                reports.append(report)
        log.update(updated=now.isoformat(timespec="minutes"),reports=reports)
        settle(entries,now)
    tmp = LOG.with_suffix(".tmp")
    tmp.write_text(json.dumps(log,separators=(",",":"))+"\n")
    tmp.replace(LOG)


if __name__=="__main__":
    main(sys.argv[1:])
