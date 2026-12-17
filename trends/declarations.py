"""Refresh active fields and effective handicap marks without changing settled races."""
import html
import json
import re
import subprocess
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from . import engine, profiles, shortlist, util

ROOT = Path("docs/data")
URL = "https://www.sportinglife.com/racing/non-runners"

def course(name):
    return re.sub('[^a-z0-9]', '', name.lower().replace('(aw)', ''))

def withdrawals(page):
    # Require the dated race link and corresponding number and horse in the same row.
    found = set()
    for row in re.findall(r'<div class="NonRunners__Row[^"]*">(.*?)</div>', page, re.S):
        race = re.search(r'/racing/racecards/(\d{4}-\d\d-\d\d)/([^/]+)/racecard/[^"]+">(\d\d?:\d\d)</a>', row)
        horse = re.search(r'NonRunners__Horse[^"]*">\s*(\d+)\s*<a [^>]*>([^<]+)</a>', row)
        if race and horse:
            found.add((race[1],course(race[2]),race[3].zfill(5),int(horse[1]),util.norm_name(html.unescape(horse[2]))))
    return found

def penalty(race,x):
    # A recent winner must carry the age-specific excess relative to comparable
    # horses. Do not infer anything at the bottom weight or from a claim.
    if (race['region']!='gb' or race['type']!='flat' or not race['hcap']
        or not x.get('or') or not x.get('lbs') or not x.get('age')
        or not 0<(x.get('days') or 0)<=7 or not (x.get('form') or '').endswith('1')):
        return 0
    peers=[y for y in race['runners'] if y is not x and y.get('or') and y.get('lbs')
           and y.get('age') and min(4,y['age'])==min(4,x['age'])]
    if len(peers)<3 or min(y['lbs'] for y in peers)>=x['lbs']:
        return 0
    offset,n=Counter(y['lbs']-y['or'] for y in peers).most_common(1)[0]
    extra=x['lbs']-x['or']-offset
    expected=6 if x['age']<=3 else 5 if x['age']<=5 else 4
    return extra if n>=3 and n*3>=2*len(peers) and extra==expected else 0

def rescore(race):
    ren=[dict(win_age=a.get('age'),win_from_top=a.get('from_top'),win_or=a.get('or'),
              win_dec=None,win_horse=a.get('winner'),win_trainer=a.get('trainer'),
              win_jockey=a.get('jockey'),fav_won=a.get('fav_won'),ran=a.get('ran'))
         for a in race['renewals']]
    race['runners'],race['max_core']=engine.score_runners(race,engine.summarise(ren),ren)
    race['pace']=profiles.pace_map(race['runners'])

def refresh(r,z,nrs):
    old=r['runners']
    active=[]
    for x in old:
        key=(r['date'],course(r['course']),r['off'],x.get('number'),util.norm_name(x['horse']))
        if key in nrs:
            r.setdefault('withdrawn',[]).append(x['horse'])
        else:
            active.append(x)
    r['runners']=active
    changed=len(old)!=len(active)
    # Calculate all offsets before editing ratings, even in multi-winner fields.
    edits=[(x,penalty(r,x)) for x in active if not x.get('base_or')]
    for x,extra in edits:
        if extra:
            x.update(base_or=x['or'],penalty_lb=extra)
            x['or']+=extra
            changed=True
    if changed:
        rescore(r)
    if z:
        by_name={x['horse']:x for x in active}
        field=z['field']=[v for v in z['field'] if v['horse'] in by_name]
        for v in field:
            x=by_name[v['horse']]
            if x.get('base_or'):
                v.update(mark=x['or'],base_or=x['base_or'],penalty_lb=x['penalty_lb'],
                         change=x['or']-v['old'] if v['old'] else None)
        z['source']=shortlist.rank_field(field,z['exact'],z['wider'],r['type']=='flat',z['led'],z['bias'],z.get('annual'))
    return changed

def main():
    now=datetime.now(ZoneInfo('Europe/London'))
    try:
        page=subprocess.check_output(['curl','-fsSL','--max-time','20','--retry','2',URL],timeout=70).decode()
        nrs=withdrawals(page)
        if not nrs:
            print('::warning::No dated withdrawal rows found')
    except Exception as e:
        print('::warning::Withdrawal check unavailable',e)
        nrs=set()
    for ahead in (0,1):
        date=(now.date()+timedelta(days=ahead)).isoformat()
        card,short=[ROOT/k/(date+'.json') for k in ('cards','shortlists')]
        if not card.exists() or not short.exists():
            continue
        doc,data=json.loads(card.read_text()),json.loads(short.read_text())
        if doc.get('settled') or doc['generated']!=data['generated'] or doc['date']!=date:
            continue
        before=json.dumps([doc,data])
        for m in doc['meetings']:
            for r in m['races']:
                if (not ahead and r['off']<=now.strftime('%H:%M')) or r['race_id'] in doc['results']:
                    continue
                refresh(r,data['races'].get(r['race_id']),nrs)
        if before!=json.dumps([doc,data]):
            doc['revised']=data['revised']=now.isoformat(timespec='minutes')
            shortlist.save(card,doc)
            shortlist.save(short,data)
            shortlist.save(ROOT/'refresh.json',dict(version=str(int(now.timestamp()))))
            print('Updated',date)

if __name__=='__main__':
    main()
