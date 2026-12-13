"""One immutable initial collection per block. Each paid slot is write-once."""
from pathlib import Path
import sys, shutil, subprocess
from concurrent.futures import ThreadPoolExecutor
from . import utf8_env
from . import common as c

from .live5 import HERE,scenario,fingerprint,ARCH
SMOKE="--smoke" in sys.argv
BASE=HERE/".local"/("LIVE5-v3-smoke" if SMOKE else "LIVE5-v3")
PRICE=".14"
MARK="\u00d6 \u00fc \u2192 \u0141\u00f3d\u017a \u2022 \u0425\u0435\u043b\u044c\u0441\u0438\u043d\u043a\u0438 \u6771\u4eac \U0001f9f3"

def worker(n,slot,verify=False):
    from .transitous import Transitous
    def blocked(*a,**kw):raise RuntimeError("No online Transitous in LIVE5")
    Transitous.plan=Transitous.geocode=blocked
    base=BASE/str(n+1)
    c.HOME=base/slot
    c.CAP=140000000
    from .loop import initial,read,regional,cycle,replay,Dialog,PublicProfile,meter_routing,parse_scenario
    from .coverage import complete_catalog,counts
    req,answers=scenario(n)
    parse_scenario(req)
    if SMOKE:
        from .batch_mock import offline
        offline(n,slot,verify,MARK)
    if verify:
        from src.offline import deny_network
        deny_network()
        job=c.HOME/c.load(c.HOME/"job.json")
        checked=replay(job)
        final=c.load(job/"final.json")
        result=final["result"]
        return dict(status=result["status"],reason=result.get("explanation"),answers=final["answers"],submitted=len(checked),accepted=sum(i["live"]["status"] in ("conditional","passed") for i in checked),checks=checked)
    job=c.session()
    c.save(c.HOME/"job.json",job.name)
    if slot=="collect":
        config=None if n==4 else HERE/"regions"/(str(n+1)+".json")
        settings=regional(config)
        if settings.get("provider")=="transitous":raise ValueError("No automated Transitous access")
        settings["conditional"]=True
        if not SMOKE:state=initial(job,settings,req)
        from .memory import recall
        root=HERE/".local"
        if SMOKE:
            from .batch_mock import restore
            state=restore(job)
        else:
            state=recall(job,state,[root/"LIVE5-v2-run"/str(n+1)/role for role in ["collect",*ARCH]]+[root/"interactive",root/"trial",root/"LIVE5-v2"/str(n+1)/"collect",root/"LIVE5"/str(n+1)/"collect"])
        if n==4 and not SMOKE:
            from .collect_v2 import finnish
            try:state=finnish(job,state)
            except Exception as exc:
                c.save(job/"fintraffic_error.json",str(exc)[:300])
                state=read(job)
        c.save(job/"input.json",dict(request=req))
        with c.funded(job,PRICE,planning=True) as (llm,rt),meter_routing(rt):
            rt.split(extended=True)
            try:
                state=complete_catalog(job,state,req,llm,rt)
            except Exception as err:
                c.save(job/"stop.json",str(err))
        state=read(job)
        return dict(job=job.name,seal=state["seal"],counts=counts(state),code=fingerprint())
    meta=c.load(base/"collect"/"result.json")
    if meta["code"]!=fingerprint():raise RuntimeError("Frozen sources changed")
    source=base/"collect"/meta["job"]
    for p in [source/"current.json",*source.glob("catalog-*.json")]:shutil.copyfile(p,job/p.name)
    for label in c.load(job/("catalog-%s.json"%c.load(job/"current.json")["revision"])).get("fintraffic",{}):
        shutil.copyfile(source/(label+".json"),job/(label+".json"))
    for obs in c.load(job/("catalog-%s.json"%c.load(job/"current.json")["revision"]))["observations"]:
        key=obs["session"]
        if not (c.HOME/key).exists():shutil.copytree(base/"collect"/key,c.HOME/key)
    state=read(job)
    if state["seal"]!=meta["seal"]:raise RuntimeError("seed mismatch")
    c.save(job/"input.json",dict(request=req,architecture=slot,initial_seal=state["seal"]))
    with c.funded(job,PRICE,planning=True) as (llm,rt),meter_routing(rt):
        rt.split(extended=True)
        cycle(job,state,slot,req,Dialog(PublicProfile(),answers),llm,rt,1,16)
    return dict(job=job.name,seal=meta["seal"])

def run(n,slot):
    d=BASE/str(n+1)/slot
    if d.exists():return
    d.mkdir(parents=True)
    with (d/"log.txt").open("w",encoding="utf8") as log:
        for mode in (["paid"] if slot=="collect" else ["paid","verify"]):
            code=subprocess.call([sys.executable,"-X","utf8","-B","-u","-m","live.live5v3",mode,str(n+1),slot,"--smoke" if SMOKE else "--allow-api"],env=utf8_env(),stdout=log,stderr=subprocess.STDOUT)
            if code:
                c.save(d/"failure.json",dict(stage=mode,code=code))
                break

if __name__=="__main__":
    if sys.argv[1:] in (["all","--allow-api"],["all","--smoke"]):
        cases=[4] if SMOKE else list(range(5))
        if not SMOKE:
            proof=c.load(BASE.parent/"LIVE5-v3-smoke"/"passed.json")
            if proof["code"]!=fingerprint():raise RuntimeError("Repeat offline smoke first")
        if SMOKE and BASE.exists():
            from uuid import uuid4
            BASE.rename(BASE.with_name(BASE.name+"-"+uuid4().hex[:10]))
        BASE.mkdir()
        c.save(BASE/"manifest.json",dict(code=fingerprint(),cap=0 if SMOKE else 3.50,slot=0 if SMOKE else float(PRICE),online_transitous=False,start=c.utc()))
        with ThreadPoolExecutor(5) as pool:
            list(pool.map(lambda n:run(n,"collect"),cases))
        slots=[(n,a) for n in cases for a in ARCH if (BASE/str(n+1)/"collect/result.json").exists()]
        with ThreadPoolExecutor(5) as pool:list(pool.map(lambda pair:run(*pair),slots))
        c.save(BASE/"end.json",dict(end=c.utc(),code=fingerprint()))
        if SMOKE:
            from .batch_mock import confirm
            confirm(BASE,ARCH,MARK,fingerprint())
    elif len(sys.argv)==1:
        from .loop import parse_scenario,PublicProfile,disclose
        for n in range(5):
            req,answers=scenario(n)
            parse_scenario(req)
            pub=PublicProfile()
            for k,v in answers.items():pub=disclose(pub,k,v)
            print(n+1,req["destination_city"],"ready" if n==4 or (HERE/"regions"/f"{n+1}.json").exists() else "missing regional graph")
    else:
        mode,key=sys.argv[1:3]
        n=int(key)-1
        if not 0<=n<5 or (not SMOKE and "--allow-api" not in sys.argv):raise SystemExit(2)
        if mode=="block":
            run(n,"collect")
            base=BASE/key
            if not (base/"collect/result.json").exists():raise SystemExit("Collection failed")
            with ThreadPoolExecutor(4) as pool:list(pool.map(lambda a:run(n,a),ARCH))
        elif mode in ("paid","verify"):
            slot=sys.argv[3]
            if slot not in ARCH+["collect"]:raise SystemExit(2)
            result=worker(n,slot,mode=="verify")
            c.save(c.HOME/("evaluation.json" if mode=="verify" else "result.json"),result)

