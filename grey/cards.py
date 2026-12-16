"""Daily greyhound paper cards. Only publish derived figures. All times UK local."""
import csv, io, json, math, re, subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import median, mean
from zoneinfo import ZoneInfo
from pypdf import PdfReader
from history import NORTH, archive, figures, identity, north_guides, urljoin

OUT = Path('docs/data/greyhounds')
MODEL = json.loads(Path(__file__).with_name('bend.json').read_text())
TRACKS = {'Monmore':'monmoregreyhounds.com','Hove':'brightonandhovegreyhounds.co.uk','Romford':'romfordgreyhoundstadium.co.uk'}
TRACKS.update({t:'www.'+t.lower()+'-greyhounds.co.uk' for t in sorted(NORTH)})
UK = ZoneInfo('Europe/London')
DAY = timedelta(days=1)

def get(url):
    return subprocess.check_output(['curl','--proto','=https','-fsSL','--retry','1','--max-time','35',url],timeout=78)

def save(path, obj):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj, separators=(',',':'))+'\n')
    tmp.replace(path)

def form(block, dist, day, history=None, name=''):
    runs = {d:v for d,v in (history or {}).get(identity(name,dist),{}).items() if 0<(day-d).days<=90}
    printed=set()
    for stamp, metres, body, time in re.findall(
        r'^(\d\d\.\w{3}) +(\d+) +[1-6] +(.+?) +[ABDS]\d+ *\*?(\d{1,2}\.\d\d) *$',block,re.M):
        if int(metres)!=dist or re.search(r'\([A-Za-z]',body):
            continue
        when = datetime.strptime(stamp+'.2000','%d.%b.%Y').date()
        when = when.replace(year=day.year-int((when.month,when.day)>(day.month,day.day)))
        if 0 < (day-when).days <= 90 and dist/20<float(time)<dist/12:
            runs[when] = figures(float(time),body)
            printed.add(when)
    dates=sorted(runs,reverse=True)[:3]
    recovered=len(set(dates)-printed)
    if len(runs)<3:
        return dict(count=len(runs),recovered=recovered)
    times,splits,ep,outs,ins,hits=zip(*(runs[d] for d in dates))
    return dict(count=3,avg=mean(times),spread=(max(times)-min(times))*450/dist,
        early=median(splits) if all(splits) else None, recovered=recovered,
        ep=mean(ep),outs=mean(outs),ins=mean(ins),priorhit=mean(hits))

def risk(t, dogs, route):
    if 'route_'+route not in MODEL:
        return None
    a = dogs[t]
    x = {**a,'intercept':1,'route_'+route:1,'trap_'+str(t):1,'n_'+str(len(dogs)):1,
         'gap':any(i not in dogs for i in (t-1,t+1) if 1<=i<=6),
         '0':a['outs']*(6-t),'1':a['ins']*(t-1),'timed':1,'split':bool(a['early'])}
    x['spread'] = min(1,a['spread'])
    for i,side,approach,move in [(t-1,'inside_','outs','ins'),(t+1,'outside_','ins','outs')]:
        if i not in dogs:
            continue
        b = dogs[i]
        for k in ('ep','ins','outs','priorhit','pace','speed'):
            x[side+k] = b[k]
        gap = a['ep']-b['ep']
        cross = b[approach]+a[move]
        x.update({side+'present':1,side+'pacegap':gap,side+'close':abs(gap),
                  side+'matching':gap==0,side+'muchfaster':gap>.32,
                  side+'converge':cross*(1-abs(gap)),
                  side+'closing':cross*(1-min(.2,abs(a['pace']-b['pace']))*5) if a['valid'] else 0})
    z=sum(v*x.get(k,0) for k,v in MODEL.items())
    return round(100/(1+math.exp(-z)))

def assess(r, dogs, stats):
    r.update(picks=[],dogs=[],status='Incomplete form')
    if len(dogs) not in [5,6] or not re.fullmatch('[ABDS][0-9]+',r['grade']):
        r['status']='Outside rules'
        return
    full = all(a['count']==3 for a in dogs.values())
    route = r['track']+' '+str(r['dist'])
    if full:
        mid = median(a['avg'] for a in dogs.values())
        splits = [a['early'] for a in dogs.values()]
        valid = all(splits) and max(splits)-min(splits)<1.5
        for t,a in dogs.items():
            n,w,e = stats.get(route,{}).get(str(t),[0,0,0])
            a.update(edge=(w-e/30)/(n+100),n=n,valid=valid,
                     speed=max(-1,min(1,(mid-a['avg'])*450/r['dist'])),
                     pace=median(splits)-a['early'] if valid else 0)
        best = max([0]+[a['edge'] for a in dogs.values() if a['n']>=100])
        fastest = min(a['avg'] for a in dogs.values())
        r['status']='Assessed'
    for t,a in sorted(dogs.items()):
        row=dict(trap=t,recovered=a.get('recovered',0),count=a['count'])
        if a['count']==3:
            row.update(avg=round(a['avg'],4),spread=round(a['spread'],4),
                       wide=t>=5 and min(a['ep'],a['outs'])>=.66)
        if full:
            draw = a['n']>=100 and a['edge']==best and best>0
            steady = a['avg']==fastest and fastest<mid and a['spread']<=.25001
            row.update(draw=draw,steady=steady,risk=risk(t,dogs,route))
            if steady:
                if t==6 and r['grade'].startswith('D') and r['dist']<=305:
                    r['picks'].append(dict(rule='A',trap=t,name=a['name']))
                if draw:
                    r['picks'].append(dict(rule='B',trap=t,name=a['name']))
        r['dogs'].append(row)
    r['picks']=[next(p for p in reversed(r['picks']) if p['rule']==k)
                for k in sorted({p['rule'] for p in r['picks']})]

def parse(text,track,day,stats,history=None):
    header = re.search(r'(\d\d:\d\d) Race (\d+)\b',text)
    if not header:
        return
    body = text[header.end():].strip()
    spec = re.search(r'(\d+)m\s*\(([^)]+)\)',body)
    r = dict(track=track,time=header[1],race=int(header[2]),dist=int(spec[1]) if spec else 0,
             grade=spec[2] if spec else '?',picks=[],dogs=[],status='Check guide')
    marks = list(re.finditer(r'^([^\n]+)\nRuns:|^(VACANT)[ \t]*$',body,re.M))
    if len(marks)!=6 or not spec:
        return r
    dogs = {}
    for t,m in enumerate(marks,1):
        if m[1]:
            name = re.sub(r'\s*\([WM]\)$','',m[1].strip()).title()
            block = body[m.end():marks[t].start() if t<6 else None]
            dogs[t]=dict(name=name,**form(block,r['dist'],day,history,name))
    assess(r,dogs,stats)
    return r

def guides(track,days,stats):
    found = {}
    try:
        base='https://'+TRACKS[track]
        page=base+('/racing/results' if track in NORTH else '/racing/results/races')
        html=''
        try:
            html=get(page).decode()
        except Exception as ex:
            print(track,'results page unavailable',ex)
        links=[urljoin(base,l) for l in re.findall(r'href="([^"]+\.pdf)"',html,re.I)
               if ('/race-results/' in l or l.endswith('-race-results.pdf'))
               and l.startswith(('/'+track+'Greyhounds/downloads/','https://imminent-otter.files.svdcdn.com/'))]
        history=archive(track,days[0],list(dict.fromkeys(links)),get)
        if track in NORTH:
            def make(r,names,day):
                dogs={t:dict(name=name,**form('',r['dist'],day,history,name)) for t,name in names.items()}
                assess(r,dogs,stats)
            return north_guides(track,days,html,base,get,make)
        html=get(base+'/racing/advance/races').decode()
        links=re.findall(r'href="(https://imminent-otter\.files\.svdcdn\.com/production/assets/results/[^"]+/form-guides/[^"]+\.pdf)"',html,re.I)
        for url in list(dict.fromkeys(links))[:10]:
            if not any(d.strftime('%a').lower() in url.split('/')[-1].lower() for d in days):
                continue
            try:
                pages=PdfReader(io.BytesIO(get(url))).pages
                first=pages[0].extract_text()
                day=datetime.strptime(re.search(r'\d{1,2} [A-Za-z]+ 20\d\d',first)[0],'%d %B %Y').date()
                if day not in days:
                    continue
                races=[r for p in pages if (r:=parse(p.extract_text(),track,day,stats,history))]
                if races:
                    found.setdefault(day,{}).update({r['time']:r for r in races})
            except Exception as ex:
                print(track,url,ex)
    except Exception as ex:
        print(track,ex)
    return found

def update_results(day, draw, ledger, raw):
    groups = {}
    seen = 0
    for row in csv.DictReader(io.StringIO(raw.decode('utf-8-sig',errors='replace'))):
        if not row['event_dt'].startswith(day.strftime('%d-%m-%Y')):
            continue
        seen += 1
        track = row['menu_hint'].split(' ')[0]
        m = re.fullmatch(r'([ABDS]\d+) (\d+)m',row['event_name'])
        dog = re.fullmatch(r'([1-6])\. (.+)',row['selection_name'])
        if track in TRACKS and m and dog and float(row['bsp'] or 0)>1:
            key = (row['event_id'],track,m[1],int(m[2]))
            groups.setdefault(key,[]).append((int(dog[1]),dog[2],int(row['win_lose']),float(row['bsp'])))
    if seen<50:
        raise ValueError('Incomplete price file')
    norm=lambda s: re.sub('[^a-z0-9]','',s.lower())
    for (_,track,grade,dist),rows in groups.items():
        n=len(rows)
        if n not in (5,6) or len({r[0] for r in rows})!=n or sum(r[2] for r in rows)!=1:
            continue
        for t,name,won,bsp in rows:
            counts=draw['stats'].setdefault(f'{track} {dist}',{}).setdefault(str(t),[0,0,0])
            counts[0]+=1
            counts[1]+=won
            counts[2]+=30//n
            for pick in ledger:
                if (pick['date'],pick['track'],pick['grade'],pick['dist'],pick['trap'],norm(pick['name'])) == (
                        day.isoformat(),track,grade,dist,t,norm(name)):
                    pick.update(won=won,net=round(.98*(bsp-1) if won else -1,5))
    draw['through']=day.isoformat()

def main():
    now=datetime.now(UK)
    today=now.date()
    days=[today,today+DAY]
    draw=json.loads((OUT/'draw.json').read_text())
    log=OUT/'paper.json'
    ledger=json.loads(log.read_text()) if log.exists() else []
    for _ in range(10):
        d=date.fromisoformat(draw['through'])+DAY
        if d>=today:
            break
        try:
            raw=get('https://promo.betfair.com/betfairsp/prices/dwbfgreyhoundwin'+(d+DAY).strftime('%d%m%Y')+'.csv')
            update_results(d,draw,ledger,raw)
        except Exception as ex:
            print('Results pending',d,ex)
            break
    assert date.fromisoformat(draw['through'])<today
    with ThreadPoolExecutor(3) as pool:
        results=list(pool.map(lambda t: guides(t,days,draw['stats']),TRACKS))
    for d in days:
        path=OUT/(d.isoformat()+'.json')
        old=json.loads(path.read_text()) if path.exists() else {'races':[]}
        races=[]
        for track,meetings in zip(TRACKS,results):
            prior={r['time']:r for r in old['races'] if r['track']==track}
            fresh=meetings.get(d,{})
            frozen={k:v for k,v in prior.items() if d==today and k<=now.strftime('%H:%M')}
            if len(fresh)<len(prior) or not fresh:
                races.extend(prior.values())
                continue
            for k,r in fresh.items():
                if d==today and k<=now.strftime('%H:%M'):
                    if k not in prior:
                        frozen[k]=dict(r,checked=now.isoformat(timespec='minutes'),through=draw['through'],
                                       picks=[],status='Already off',dogs=[])
                    continue
                r['checked']=now.isoformat(timespec='minutes')
                r['through']=draw['through']
                frozen[k]=r
            races.extend(frozen.values())
        races.sort(key=lambda r:r['time'])
        print(d,len(races),sum(r['status']=='Assessed' for r in races))
        save(path,dict(date=d.isoformat(),checked=now.isoformat(timespec='minutes'),through=draw['through'],races=races))
        if d==today:
            ledger=[p for p in ledger if p['date']!=d.isoformat()]
            for r in races:
                for p in r['picks']:
                    ledger.append(dict(p,date=d.isoformat(),**{k:r[k] for k in ('track','grade','dist','time')}))
    save(log,ledger)
    save(OUT/'draw.json',draw)

if __name__=='__main__':
    main()
