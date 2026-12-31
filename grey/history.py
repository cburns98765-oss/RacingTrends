"""Collect limited rolling form features. Never retain the source PDFs or race comments."""
import hashlib
import io
import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin
from pypdf import PdfReader

NORTH = {'Newcastle','Sunderland'}
CACHE = Path('.grey-form')
PATTERNS = [
    r'(^|,| )(EP|EPace|QAw|QAway|VQAw|VQAway)(,|$| )',
    r'(^|,| |-)W(ide)?([0-9,]|$)|Wide',
    r'Rls|Rails',
    r'(Crd|Crowded|Bmp|Bumped|Blk|Baulked|Balked|FcdTCk|FcdToCk|FcdCk|Checked|ForcedToCheck) *1($|[,&+ -])'
]

def identity(name,dist):
    key=str(dist)+'/'+re.sub('[^a-z0-9]','',name.lower())
    return hashlib.sha256(key.encode()).hexdigest()[:20]

def figures(time,body):
    m=re.match(r'(\d{1,2}\.\d\d) ',body)
    split=float(m[1]) if m and 1<float(m[1])<20 else None
    return [time,split]+[int(bool(re.search(pattern,body,re.I))) for pattern in PATTERNS]

def report_day(text):
    return datetime.strptime(re.search(r'\d{1,2} [A-Za-z]+ 20\d\d',text)[0],'%d %B %Y').date()

def parts(text,sep):
    matches=list(re.finditer(sep,text,re.M))
    for i,m in enumerate(matches):
        yield m,text[m.end():matches[i+1].start() if i+1<len(matches) else None]

def minutes(h,m):
    return int(h)*60+int(m)

def results(text):
    going={}
    for h,m,g in re.findall(r'^OFF (\d\d):(\d\d):\d\d .*? (N|[+-]\d+) *$',text,re.M):
        going[minutes(h,m)]=0 if g=='N' else int(g)
    rows={}
    for race,block in parts(text,r'^Race \d+ (\d\d)[.:](\d\d) (\d+)m Flat \(([^)]+)\)'):
        if not re.fullmatch(r'[ABDS]\d+',race[4]):
            continue
        dist=int(race[3])
        shifts=[v for k,v in going.items() if 0<=k-minutes(race[1],race[2])<=4]
        if len(shifts)!=1 or abs(shifts[0])>150:
            continue
        pattern=r'^(.+?) [1-6] ((?:\d{1,2}\.\d\d )?[\d-]+ \d(?:st|nd|rd|th) .+?) \d\d\.\d+ \S+ (\d{1,2}\.\d\d) *$'
        for name,body,raw in re.findall(pattern,block,re.M):
            time=round(float(raw)+shifts[0]/100,2)
            if dist/20<time<dist/12:
                rows[identity(re.sub(r' \(Res\)$','',name),dist)]=figures(time,body)
    return rows

def archive(track,day,links,get):
    CACHE.mkdir(exist_ok=True)
    file=CACHE/(track+'.json')
    existing=json.loads(file.read_text()) if file.exists() else {}
    cutoff=(day-timedelta(days=90)).isoformat()
    saved={k:v for k,v in existing.items() if cutoff<=v[0]<=day.isoformat()}
    # Never use results from the race date. Refresh recent documents for corrections.
    for i,url in enumerate(links[:32]):
        key=hashlib.sha256(url.encode()).hexdigest()[:20]
        if key in saved and i>=2:
            continue
        try:
            text='\n'.join(p.extract_text() for p in PdfReader(io.BytesIO(get(url))).pages)
            stamp=report_day(text)
            if track.upper() not in text.upper() or not cutoff<=stamp.isoformat()<=day.isoformat():
                continue
            rows=results(text)
            if rows:
                saved[key]=[stamp.isoformat(),rows]
        except Exception as ex:
            print(track,'result unavailable',ex)
    temp=file.with_suffix('.tmp')
    temp.write_text(json.dumps(saved,separators=(',',':')))
    temp.replace(file)
    history={}
    for stamp,rows in saved.values():
        for key,values in rows.items():
            history.setdefault(key,{})[datetime.fromisoformat(stamp).date()]=values
    return history

def northern(text,track):
    for m,block in parts(text,r'^Race (\d+) (\d\d:\d\d) (\d+)m Flat \(([^)]+)\)'):
        r=dict(track=track,time=m[2],race=int(m[1]),dist=int(m[3]),grade=m[4],
               picks=[],dogs=[],status='Check guide')
        traps=re.findall(r"^([1-6]) ([A-Z0-9'’.-]+(?: [A-Z0-9'’.-]+)*)(?= \(| [A-Z][a-z]| *$)",block,re.M)
        if [t for t,_ in traps]!=list('123456'):
            yield r,None
        else:
            yield r,{int(t):name.title() for t,name in traps if name!='VACANT'}

def filename_date(rel):
    # Track filenames may omit leading zeroes. Match a complete calendar date,
    # not a substring of another day (e.g. 1 January vs 11 January).
    matches=re.findall(r'(?<!\d)(\d{1,2})-(\d{1,2})-(\d{4})(?!\d)',rel.rsplit('/',1)[-1])
    if len(matches)!=1:
        return None
    d,m,y=map(int,matches[0])
    try:
        return datetime(y,m,d).date()
    except ValueError:
        return None

def north_guides(track,days,html,base,get,make):
    found={}
    for rel in re.findall(r'href="(/[^"]+racecard\.pdf)"',html,re.I):
        expected=filename_date(rel)
        if expected not in days:
            continue
        try:
            text='\n'.join(p.extract_text() for p in PdfReader(io.BytesIO(get(urljoin(base,rel)))).pages)
            day=report_day(text)
            if day != expected:
                continue
            for r,names in northern(text,track):
                if not re.fullmatch(r'[ABDS]\d+',r['grade']):
                    r['status']='Outside rules'
                elif names is not None:
                    make(r,names,day)
                found.setdefault(day,{})[r['time']]=r
        except Exception as ex:
            print(track,'card unavailable',ex)
    return found
