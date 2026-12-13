"""Offline-only transport doubles. Real catalog, decisions, state persistence and replay."""
from pathlib import Path
import json,shutil,sys,os
from . import common as c
from .live5 import HERE
ROOT=HERE/".local/LIVE5-v2-run/5"

def restore(job):
    from .revisions import read
    root=ROOT/"collect"
    archive=root/c.load(root/"job.json")
    for p in archive.glob("*.json"):
        if p.name.startswith("catalog-") or p.stem in ("current","outbound","return","stations"):
            shutil.copyfile(p,job/p.name)
    meta=c.load(root/"result.json")
    for obs in c.load(job/("catalog-%s.json"%c.load(job/"current.json")["revision"]))["observations"]:
        key=obs["session"]
        if not (job.parent/key).exists():shutil.copytree(root/key,job.parent/key)
    state=read(job)
    assert state["seal"]==meta["seal"]
    assert any(r["price"]["amount_minor"] is None for r in state["catalogs"]["transport"]["items"])
    return state

def offline(n,slot,verify,mark):
    from src.offline import deny_network
    deny_network()
    assert n==4
    print(mark,flush=True)
    print(mark,file=sys.stderr,flush=True)
    if verify:return
    from . import loop
    from .region import ValhallaClient
    from .core.routing.exceptions import ServerUnavailable
    def unavailable(*a,**kw):
        raise ServerUnavailable("offline archive miss")
    ValhallaClient.request=unavailable
    from src.llm import Reply, ScriptedClient
    from .core.architectures import sequential_pool
    from .boarding import install_scheduler
    from types import SimpleNamespace
    from datetime import datetime,timezone,timedelta
    install_scheduler()
    now=datetime(2027,1,1,tzinfo=timezone.utc)
    x=SimpleNamespace(remaining_minor=None,costs_minor={"city":None},arrival=now,cutoff=now+timedelta(minutes=1),intent=SimpleNamespace(stops=[]))
    bounds={"2027-01-01/lunch":{"minutes":2,"group_minor":123}}
    assert sequential_pool.reserve_issue(x,bounds,"UTC")["code"]=="meal_time_reserve"
    x.cutoff+=timedelta(hours=1)
    assert sequential_pool.reserve_issue(x,bounds,"UTC") is None and x.remaining_minor is None
    x.remaining_minor=122
    x.costs_minor={}
    assert sequential_pool.reserve_issue(x,bounds,"UTC")["code"]=="meal_reserve"
    def replies():
        path=ROOT/slot/c.load(ROOT/slot/"job.json")/"events.jsonl"
        for e in map(json.loads,path.read_bytes().splitlines()):
            if e['kind']=="research_start":break
            if e['kind']=="llm_response":
                out=e["output"]
                yield Reply(output=out,text=out[0].get("content","") if out else "")
        raise c.LimitExceeded("offline trace ended")
    c.client=lambda:ScriptedClient(replies())
    def no_new(job,state,need,*a,**kw):
        return state,dict(need,status="no_verified_match",ids=[])
    loop.refresh=no_new
    if slot=="collect":
        from . import coverage
        def mock_scan(d,llm,rt,kind,task,steps):
            print(mark,kind,flush=True)
            c.save(d/(kind+"-actions.json"),[dict(action="search",value=mark)])
        coverage.scan=mock_scan
        loop.finish_capture=no_new
    c.save(c.HOME/"pid.json",os.getpid())

def confirm(base,roles,mark,code):
    root=base/"5"
    seed=c.load(root/"collect/result.json")
    assert c.load(root/"collect"/seed["job"]/"coverage.json")["waves"]
    assert len({c.load(root/a/"pid.json") for a in roles})==4
    for a in ["collect",*roles]:
        d=root/a
        assert not (d/"failure.json").exists(),a
        assert (d/"log.txt").read_text("utf8").count(mark)>=2
        job=d/c.load(d/"job.json")
        assert not (job/"stop.json").exists()
        if a=="collect":continue
        assert c.load(d/"result.json")["seal"]==seed["seal"]
        assert c.load(job/"usage.json")["llm_calls"]>0
        assert c.load(d/"evaluation.json")["status"]!="error"
        assert not any(e["kind"]=="agent_error" for e in map(json.loads,(job/"events.jsonl").read_bytes().splitlines()))
    c.save(base/"passed.json",dict(code=code,seed=seed["seal"],roles=roles))
    print("Offline batch passed",mark)
