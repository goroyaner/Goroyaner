"""Central data collector for Goroyaner; Python standard library only.
Only fixed, reviewed upstream endpoints are fetched. Never user input.
Keep the last valid data on upstream errors; display collection time.
"""
import json, math, os, re, struct, time, urllib.parse, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(os.environ.get("GORO_DATA_DIR",ROOT/"generated"))
UA = "Goroyaner/4.0 (+https://goroyaner.de; tobias@goroyaner.de)"
NOW = datetime.now(timezone.utc)
SEASON = NOW.year if NOW.month>=7 else NOW.year-1
CURRENT="temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m,is_day,wind_direction_10m,wind_gusts_10m,pressure_msl,cloud_cover"
HOURLY="temperature_2m,precipitation_probability,precipitation,weather_code,wind_speed_10m,wind_gusts_10m,visibility,dew_point_2m"
DAILY="weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset,precipitation_sum,wind_gusts_10m_max,sunshine_duration,uv_index_max"
BOX=[5.0,46.0,16.0,56.0] # lon,lat bounds; BBOX in EPSG:3857
HALF=20037508.342789244
def xy(lon,lat):
    return lon*HALF/180, math.asinh(math.tan(math.radians(lat)))*HALF/math.pi
BBOX=[*xy(*BOX[:2]),*xy(*BOX[2:])]
W=1000
H=round(W*(BBOX[3]-BBOX[1])/(BBOX[2]-BBOX[0]))
def stamp(d=NOW): return d.isoformat().replace("+00:00","Z")
def read_json(p, default=None):
    try:return json.loads(p.read_text(encoding="utf-8"))
    except (OSError,ValueError):return default
def atomic(p, data):
    p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_suffix(p.suffix+".tmp");tmp.write_bytes(data);tmp.replace(p)
def save(p, data):atomic(p,json.dumps(data,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode())
def load(name,default=None):return read_json(OUT/name,default)
def elapsed(s):
    try:return (NOW-datetime.fromisoformat(s.replace("Z","+00:00"))).total_seconds()
    except (ValueError,TypeError,AttributeError):return float("inf")
def fetch(url,limit=15_000_000):
    req=urllib.request.Request(url,headers={"User-Agent":UA,"Accept":"*/*"})
    with urllib.request.urlopen(req,timeout=22) as r:
        data=r.read(limit+1)
        if len(data)>limit:raise ValueError("Response too large")
        return data
def get(url):return json.loads(fetch(url))
def report(name,e):print(f"{name}: {type(e).__name__}: {str(e)[:170]}",flush=True)
def attempt(name,task):
    try:task()
    except Exception as e:report(name,e)
def weather():
    places=read_json(ROOT/"data/places.json")
    for start in range(0,len(places),6):
        group=places[start:start+6]
        params=dict(latitude=",".join(str(p["latitude"]) for p in group),longitude=",".join(str(p["longitude"]) for p in group),current=CURRENT,hourly=HOURLY,daily=DAILY,timezone="Europe/Berlin",forecast_days=14)
        try:
            values=get("https://api.open-meteo.com/v1/forecast?"+urllib.parse.urlencode(params))
            if isinstance(values,dict):values=[values]
            if len(values)!=len(group):raise ValueError("Location count mismatch")
            for p,d in zip(group,values):
                if not d.get("current",{}).get("time") or not d.get("daily",{}).get("time") or not d.get("hourly",{}).get("time"):continue
                save(OUT/"weather"/(p["id"]+".json"),{"collectedAt":stamp(),"place":p,"data":d})
        except Exception as e:report("weather",e)
        time.sleep(0.7)
def map_data():
    if (OUT/"map.json").exists():return
    # Public domain Natural Earth, reduced to European features; no OSM tiles.
    url="https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_0_countries.geojson"
    raw=get(url);polygons=[]
    for f in raw["features"]:
        g=f.get("geometry") or {};co=g.get("coordinates",[])
        polys=[co] if g.get("type")=="Polygon" else co if g.get("type")=="MultiPolygon" else []
        for poly in polys:
            if not poly or not poly[0]:continue
            ring=poly[0];xs=[t[0] for t in ring];ys=[t[1] for t in ring]
            if max(xs)<-15 or min(xs)>35 or max(ys)<35 or min(ys)>65:continue
            polygons.append([[[round(t[0],4),round(t[1],4)] for t in r] for r in poly])
    if not polygons:raise ValueError("No map polygons")
    save(OUT/"map.json",{"source":"Natural Earth (public domain)","polygons":polygons})
def png_ok(data,dimensions=None):
    if len(data)<40 or data[:8]!=b"\x89PNG\r\n\x1a\n" or data[12:16]!=b"IHDR" or data[-8:-4]!=b"IEND":return False
    w,h=struct.unpack(">II",data[16:24])
    return 0<w<=3000 and 0<h<=3000 and (dimensions is None or (w,h)==dimensions)
def radar():
    base="https://maps.dwd.de/geoserver/dwd/wms?"
    latest=datetime.fromtimestamp((int(NOW.timestamp())//300-2)*300,timezone.utc)
    times=[latest-timedelta(minutes=n) for n in range(60,-1,-5)]
    folder=OUT/"radar";folder.mkdir(parents=True,exist_ok=True)
    frames=[]
    for dt in times:
        filename=dt.strftime("%Y%m%dT%H%M")+".png";target=folder/filename
        if not target.exists():
            params=dict(service="WMS",version="1.1.1",request="GetMap",layers="dwd:RADOLAN-RY",styles="",srs="EPSG:3857",bbox=",".join(map(str,BBOX)),width=W,height=H,format="image/png",transparent="true",time=stamp(dt))
            try:
                content=fetch(base+urllib.parse.urlencode(params),5_000_000)
                if not png_ok(content,(W,H)):raise ValueError("Invalid radar PNG or service exception")
                atomic(target,content)
            except Exception as e:report("radar "+filename,e)
            time.sleep(.5)
        if target.exists() and png_ok(target.read_bytes(),(W,H)):frames.append({"time":stamp(dt),"file":filename})
    # Retain most recent previous frames if service is down. Never invent frames.
    if not frames:
        prev=load("radar/index.json",{})
        frames=[x for x in prev.get("frames",[]) if re.fullmatch(r"\d{8}T\d{4}\.png",x.get("file","")) and (folder/x["file"]).exists()]
    if frames:
        save(folder/"index.json",{"collectedAt":stamp(),"bbox":BBOX,"width":W,"height":H,"frames":frames})
        retain={f["file"] for f in frames}
        for p in folder.glob("*.png"):
            if p.name not in retain and p.name!="legend.png":p.unlink()
    if not (folder/"legend.png").exists():
        try:
            png=fetch(base+urllib.parse.urlencode(dict(service="WMS",version="1.1.1",request="GetLegendGraphic",format="image/png",layer="dwd:RADOLAN-RY")))
            if png_ok(png):atomic(folder/"legend.png",png)
        except Exception as e:report("legend",e)
league_cooldown=0
def league_json(path):
    # Sequential and deliberately spaced; don't retry immediately after rate limits.
    global league_cooldown
    if time.monotonic()<league_cooldown:raise RuntimeError("OpenLigaDB cooldown")
    time.sleep(1.3)
    try:return get("https://api.openligadb.de/"+path)
    except urllib.error.HTTPError as e:
        if e.code==429 or e.code>=500:league_cooldown=time.monotonic()+120
        raise
def relevant(l):
    n=str(l.get("leagueName","")).lower()
    return l.get("leagueShortcut")=="bl1" or (not re.search(r"frauen|women|u\s*19|u\s*17|jugend|junior|regionalliga|oberliga|handball|eishockey|basketball",n) and re.search(r"dfb.?pokal|champions league|europa league|conference league|supercup",n))
def team(t):return {k:t.get(k) for k in ("teamName","shortName") if t.get(k) is not None}
def match(m,l):
    result={k:m.get(k) for k in ("matchID","matchDateTimeUTC","matchDateTime","matchIsFinished")}
    result.update(team1=team(m.get("team1") or {}),team2=team(m.get("team2") or {}),leagueShortcut=l["leagueShortcut"],leagueName=l.get("leagueName","Wettbewerb"),matchResults=[{k:r.get(k) for k in ("resultTypeID","resultName","resultOrderID","pointsTeam1","pointsTeam2")} for r in (m.get("matchResults") or [])],groupOrderID=(m.get("group") or {}).get("groupOrderID"))
    return result
def football(year):
    filename=f"football/{year}.json";previous=load(filename,{})
    old_games=previous.get("matches",[])
    active=False;active_groups={}
    for m in old_games:
        if m.get("matchIsFinished"):continue
        s=m.get("matchDateTimeUTC") or m.get("matchDateTime")
        try:
            d=datetime.fromisoformat(s.replace("Z","+00:00"))
            if not d.tzinfo:d=d.replace(tzinfo=timezone.utc)
            if -3*3600<(d-NOW).total_seconds()<3600:
                active=True
                if m.get("groupOrderID") is not None:active_groups.setdefault(m.get("leagueShortcut"),set()).add(m["groupOrderID"])
        except (ValueError,AttributeError):pass
    if previous.get("collectedAt") and elapsed(previous["collectedAt"])<(0 if active else 6*3600) and not previous.get("partial"):return
    full=not previous.get("leagues") or elapsed(previous.get("fullCollectedAt"))>=6*3600
    checks=dict(previous.get("checks",{}))
    if not full and active and active_groups:
        changed=set()
        for key,groups in active_groups.items():
            if not isinstance(key,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,30}",key):continue
            for group in groups:
                if not str(group).isdigit():continue
                try:
                    value=league_json(f"getlastchangedate/{key}/{year}/{group}")
                    k=f"{key}/{group}"
                    if checks.get(k)!=value:changed.add(key);checks[k]=value
                except Exception as e:report("lastchangedate",e)
        if not changed:
            return
        leagues=previous["leagues"]
    else:
        full=True;changed=set()
        leagues=league_json(f"getavailableleagues/{year}")
    if not isinstance(leagues,list):raise ValueError("Invalid league list")
    selected={"bl1":{"leagueShortcut":"bl1","leagueName":"Bundesliga"}}
    for l in leagues:
        key=l.get("leagueShortcut","")
        if relevant(l) and re.fullmatch(r"[a-zA-Z0-9_-]{1,30}",key):selected.setdefault(key,{"leagueShortcut":key,"leagueName":str(l.get("leagueName","Wettbewerb"))})
    games=[];failed=False
    for key,l in list(selected.items())[:12]:
        if not full and key not in changed:
            games.extend(m for m in old_games if m.get("leagueShortcut")==key)
            continue
        try:
            matches=league_json(f"getmatchdata/{key}/{year}")
            if not isinstance(matches,list):raise ValueError("Invalid results")
            for m in matches:
                if any(re.search(r"werder\s*bremen",str((m.get(x) or {}).get("teamName","")),re.I) for x in ("team1","team2")):
                    games.append(match(m,l))
        except Exception as e:
            report("football "+key,e);failed=True;games.extend(m for m in old_games if m.get("leagueShortcut")==key)
    try:
        table=league_json(f"getbltable/bl1/{year}") if full or "bl1" in changed else previous.get("table",[])
        if not isinstance(table,list):raise ValueError("Invalid table")
        table=[{k:r.get(k) for k in ("teamName","shortName","matches","goalDiff","points")} for r in table]
    except Exception as e:report("table",e);failed=True;table=previous.get("table",[])
    if games or table:
        save(OUT/filename,{"collectedAt":stamp() if not failed else previous.get("collectedAt",stamp()),"fullCollectedAt":stamp() if full and not failed else previous.get("fullCollectedAt"),"season":year,"matches":games,"table":table,"partial":failed,"leagues":list(selected.values()),"checks":checks if not failed else previous.get("checks",{}),"license":"ODbL 1.0; source OpenLigaDB"})
def football_all():
    attempt("football current",lambda:football(SEASON))
    # Gradually populate historical seasons. Never poll completed archives every run.
    for year in range(SEASON-1,max(2013,SEASON-9),-1):
        p=load(f"football/{year}.json",{})
        if not p.get("collectedAt") or (p.get("partial") and elapsed(p["collectedAt"])>86400):
            attempt("football archive",lambda:football(year))
            break
def traffic():
    settings=read_json(ROOT/"data/settings.json",{})
    if settings.get("traffic_redistribution_confirmed") is not True:
        save(OUT/"traffic.json",{"enabled":False,"reason":"Nutzungsrechte für die Weiterveröffentlichung werden noch geprüft."})
        return
    results=[];failed=False
    for road in ("A1","A27","A281"):
        for kind in ("warning","roadworks","closure"):
            try:
                d=get(f"https://verkehr.autobahn.de/o/autobahn/{road}/services/{kind}")
                items=d.get(kind,d.get(kind+"s"))
                if not isinstance(items,list):raise ValueError("Invalid traffic response")
                count=0
                for item in items:
                    p=item.get("coordinate") or {}
                    try:lat=float(p.get("lat",p.get("latitude")));lon=float(p.get("long",p.get("lon",p.get("longitude"))))
                    except (ValueError,TypeError):continue
                    a=math.sin(math.radians(lat-53.0793)/2)**2+math.cos(math.radians(53.0793))*math.cos(math.radians(lat))*math.sin(math.radians(lon-8.8017)/2)**2
                    if 6371*2*math.asin(math.sqrt(min(1,a)))<=35:count+=1
                results.append({"road":road,"kind":kind,"count":count})
            except Exception as e:report("traffic",e);failed=True
            time.sleep(.5)
    if results:save(OUT/"traffic.json",{"enabled":True,"collectedAt":stamp(),"groups":results,"partial":failed})
def main():
    OUT.mkdir(parents=True,exist_ok=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda item:attempt(*item),[("weather",weather),("map",map_data),("radar",radar),("football",football_all),("traffic",traffic)]))
    print("Collector finished; successful results saved, missing services remain explicitly unavailable.")
if __name__=="__main__":main()
