"""Single user-initiated live trip. No batch entry point."""
import argparse
from pathlib import Path
from . import common as c
HERE=Path(__file__).resolve().parent
def summary(job,checks):
    final=c.load(job/"final.json")
    details=[]
    for row in checks:
        live=row["live"]
        evidence=live.get("evidence",[])
        details.append(dict(id=row["id"],logistics=live.get("logistics"),budget=live.get("budget"),
            commercial=live.get("commercial"),unpriced=[e["id"] for e in evidence if e["price_kind"]=="unknown"],
            estimates=[e["id"] for e in evidence if e["price_kind"]=="estimated"],
            sources=evidence,blockers=live.get("blockers"),assumptions=live.get("assumptions")))
    c.save(job/"dimensions.json",details)
    print("Replay",len(checks),final["result"]["status"])


def main():
    c.HOME=HERE/".local"/"interactive"
    c.CAP=150000000
    from .loop import initial,read,regional,meter_routing,cycle,Dialog,PublicProfile,replay
    from .journeys import setup,trip_request
    from .transitous import CREDIT
    from .coverage import complete_catalog,counts
    from .conditional import publish_rail
    from .offers import reference_rate
    parser=argparse.ArgumentParser()
    import sys
    if sys.argv[1:2]==["--resume-draft"]:
        from .resume import resume
        from .revisions import directory
        if len(sys.argv)!=6 or sys.argv[5]!="--allow-api":raise SystemExit(2)
        return summary(*resume(directory(sys.argv[2]),sys.argv[3],sys.argv[4]))
    if sys.argv[1:2]==["--continue-collected"]:
        import shutil
        from .revisions import directory,promote
        if len(sys.argv)!=4 or sys.argv[3]!="--allow-api":raise SystemExit(2)
        parent=directory(sys.argv[2])
        pack=c.load(parent/"input.json")
        request=pack["request"]
        if (parent/"final.json").exists() or list(parent.glob("pass-*.json")):raise ValueError("Planning already started")
        state=read(parent)
        job=c.session()
        print(job,flush=True)
        print(CREDIT,flush=True)
        for f in [parent/"current.json",parent/"input.json",*parent.glob("catalog-*.json"),*parent.glob("rail-*.json")]:
            shutil.copyfile(f,job/f.name)
        c.save(job/"parent.json",dict(session=parent.name,seal=state["seal"]))
        for update in c.load(parent/"coverage.json")["waves"]:
            if not update.get("session"):continue
            folder=directory(update["session"])
            for name in ("cards","extraction","retry"):
                file=folder/(name+".json")
                if not file.exists():continue
                raw=c.load(file)
                state,result=promote(job,state,folder,update["kind"],raw if name=="cards" else raw["offers"])
                print(update["kind"],result,flush=True)
        state=read(job)
        print(counts(state),flush=True)
        with c.funded(job,".11",planning=True) as (llm,rt),meter_routing(rt):
            rt.split(extended=True)
            cycle(job,state,pack["architecture"],request,Dialog(PublicProfile(),None),llm,rt,1,16)
        summary(job,replay(job))
        return
    parser.add_argument("trip",nargs=4)
    parser.add_argument("--region",type=Path)
    parser.add_argument("--countries",nargs=2,required=True)
    parser.add_argument("--rail",nargs=2,required=True)
    parser.add_argument("--currency",required=True)
    parser.add_argument("--budget-minor",required=True,type=int)
    parser.add_argument("--adults",required=True,type=int)
    parser.add_argument("--interests",nargs="+",required=True)
    parser.add_argument("--notes",required=True)
    parser.add_argument("--budget-usd",type=str,default=".09")
    parser.add_argument("--arch",choices=list(c.load(HERE/"planners.json")),default="blackboard")
    parser.add_argument("--allow-api",action="store_true",required=True)
    args=parser.parse_args()
    print(CREDIT,flush=True)
    job=c.session()
    print(job,flush=True)
    request=trip_request(args.trip,args.currency,args.budget_minor,args.adults)
    request.update(snapshot_id="live_"+job.name,schema_version="0.2.0",is_template=False,notes=args.notes)
    request["preferences"]["interests"]=args.interests
    settings=regional(args.region)
    settings["conditional"]=True
    domestic=args.countries==["FI","FI"]
    if domestic:
        request["timezone"]="Europe/Helsinki"
    else:
        if not args.region:parser.error("Local walking region required")
        settings=dict(regional("transitous"),walking=settings,conditional=True)
        setup(job,settings,request,args.countries,args.rail)
        settings["online"]=False
    if args.currency!="EUR":settings["fx"]=reference_rate(args.currency)
    state=initial(job,settings,request)
    if domestic:
        from .collect_v2 import finnish
        state=finnish(job,state)
    else:
        state=publish_rail(job,state)
    print("Schedules",counts(state),flush=True)
    c.save(job/"input.json",dict(request=request,architecture=args.arch))
    from .memory import recall
    state=recall(job,state)
    print("Recent verified sources",counts(state),flush=True)
    with c.funded(job,args.budget_usd,planning=True) as (llm,rt),meter_routing(rt):
        rt.split(extended=True)
        state=complete_catalog(job,state,request,llm,rt)
        print("Catalog",counts(state),flush=True)
        cycle(job,state,args.arch,request,Dialog(PublicProfile(),None),llm,rt,1,16)
    summary(job,replay(job))

if __name__=="__main__":main()
