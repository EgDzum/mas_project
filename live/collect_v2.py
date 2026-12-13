"""LIVE5-v2. Five independent write-once collection slots only."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import gzip, json, subprocess, sys
from urllib.request import Request, urlopen
from . import utf8_env
from . import common as c
from .live5 import HERE, fingerprint, scenario

BASE=HERE/".local"/"LIVE5-v2"

def finnish(job,state):
    from .rail import collect,services
    from .revisions import commit,digest
    from copy import deepcopy
    pilot=state["manifest"]["pilot"]
    towns=[pilot["origin"],pilot["destination"]]
    if pilot["timezone"]!="Europe/Helsinki":raise ValueError("Finnish timetable requires Finnish local time")
    url="https://rata.digitraffic.fi/api/v1/metadata/stations"
    with urlopen(Request(url,headers={"Digitraffic-User":"mas-project/live-demo","Accept-Encoding":"gzip","Accept":"application/json"}),timeout=30) as resp:
        body=resp.read()
        if resp.headers.get("Content-Encoding")=="gzip":body=gzip.decompress(body)
    stations=json.loads(body)
    stamp=c.utc()
    c.save(job/"stations.json",dict(url=url,checked=stamp,data=stations))
    points={}
    for town in towns:
        row,=[r for r in stations if r["stationName"].casefold() in (town.casefold(),town.casefold()+" asema") and r["passengerTraffic"] and r["countryCode"]=="FI"]
        code=row["stationShortCode"]
        points[code]=dict(id=code,city=town,name=row["stationName"],kind="station",address=row["stationName"]+", "+town,latitude=row["latitude"],longitude=row["longitude"],source_url=url,checked_at=stamp)
    collect(job,*points,pilot["departure_date"],pilot["return_date"])
    trial=deepcopy(state)
    trial["locations"].extend(points.values())
    trial["fintraffic"]={"stations":digest(c.load(job/"stations.json"))}
    for direction in ("outbound","return"):
        data=c.load(job/(direction+".json"))
        trial["fintraffic"][direction]=digest(data)
        def station(code):
            return dict(id=code,name=points[code]["name"],city=points[code]["city"],address=None)
        for name,a,b in services(data,pilot["timezone"]):
            trial["catalogs"]["transport"]["items"].append(dict(
                id="train"+digest([name,a.isoformat(),direction])[:16],name=name,mode="train",direction=direction,
                service_date=data["day"],from_station=station(data["a"]),to_station=station(data["b"]),
                departure_at=a.isoformat(),arrival_at=b.isoformat(),seat_class=None,availability_status="unknown",
                source_url=data["url"],checked_at=data["checked"],additional_sources=[],
                notes="Fintraffic timetable only. Fare, boarding conditions and availability unknown.",
                original_fields=dict(conditional=True,direct_service=True,international=False,boarding_conditions=None,route_number=name),
                price=dict(amount_minor=None,currency=pilot["currency"],price_unit="adult_ticket",price_kind="unknown",includes_mandatory_fees=None)))
    return commit(job,trial)

def worker(n):
    c.HOME=BASE/str(n+1)/"collect"
    c.CAP=200000000
    from .loop import initial,read,regional,meter_routing
    from .coverage import gather,counts
    req,_=scenario(n)
    job=c.session()
    c.save(c.HOME/"job.json",job.name)
    settings=regional(None if n==4 else HERE/"regions"/(str(n+1)+".json"))
    if settings.get("provider")=="transitous":raise ValueError("No automated Transitous access")
    settings["conditional"]=True
    state=initial(job,settings,req)
    c.save(job/"input.json",dict(request=req))
    if n==4:
        try:state=finnish(job,state)
        except Exception as e:
            c.save(job/"rail_error.json",str(e))
            print("Fintraffic",type(e).__name__,str(e)[:250])
            state=read(job)
    with c.funded(job,".20",planning=True) as (llm,rt),meter_routing(rt):
        rt.split(extended=True)
        try:
            with rt.research():gather(job,state,req,llm,rt,16)
        except c.LimitExceeded as err:c.save(job/"stop.json",str(err))
    state=read(job)
    c.save(c.HOME/"result.json",dict(job=job.name,seal=state["seal"],counts=counts(state),code=fingerprint()))

def launch(n):
    d=BASE/str(n+1)/"collect"
    d.mkdir(parents=True)
    with (d/"log.txt").open("x",encoding="utf8") as log:
        rc=subprocess.call([sys.executable,"-X","utf8","-B","-u","-m","live.collect_v2","--allow-api",str(n)],env=utf8_env(),stdout=log,stderr=subprocess.STDOUT)
    print(n+1,rc,flush=True)
    if rc:c.save(d/"failure.json",dict(code=rc))

if __name__=="__main__":
    if sys.argv[1:]==["--allow-api"]:
        BASE.mkdir()
        with ThreadPoolExecutor(5) as pool:list(pool.map(launch,range(5)))
    elif len(sys.argv)==3 and sys.argv[1]=="--allow-api" and sys.argv[2] in list("01234"):
        i=int(sys.argv[2])
        (BASE/str(i+1)/"collect"/"started").touch(exist_ok=False)
        worker(i)
    else:raise SystemExit(2)
