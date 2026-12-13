"""Local UI adapter. Never write into a benchmark tree."""
import json, os, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
SESSIONS = HERE / ".sessions"
ARCH = {"workflow":"Fixed Workflow","single_agent":"Single Agent","mas":"Simple MAS","blackboard":"Blackboard MAS"}
NAMES = dict(ARCH, no_questions="Blackboard · без вопросов", no_verifier="Blackboard · без Verification Agent")
CODES = dict(zip("WSMBQV", NAMES.values()))
SNAP = ROOT/"data/helsinki/snapshot"
MARK = ROOT/"data/benchmark/hel20.json"

def read(p):
    return json.loads(p.read_bytes())

def save(p, value):
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(value,ensure_ascii=False,allow_nan=False),encoding="utf-8")
    tmp.replace(p)

def archive(sid,variant,rep):
    from benchmark import hel20,hel5
    if rep==1 and variant in ARCH:
        return hel20.LIVE/f"{sid}-{variant}"/"full"
    return hel5.ROOT_RUN/hel5.name(sid,variant,rep)/"full"

def replay(sid,variant,rep):
    from benchmark import hel20,hel5
    if rep==1 and variant in ARCH:
        hel20.inspect(hel20.LIVE,sid,variant,True)
    else:
        hel5.inspect(hel5.ROOT_RUN,sid,variant,rep,True)

def events(path):
    if not path.exists():return []
    rows=[]
    with path.open("rb") as stream:
        for line in stream:
            try:rows.append(json.loads(line))
            except json.JSONDecodeError:
                if line.endswith(b"\n"):raise
    return rows

def config(arch):
    from benchmark.hel20 import base,hel20_config,CASES
    from src.experiment_contract import settings
    # Obtain the exact frozen resource/model contract, never a hidden profile.
    cfg=hel20_config(base(arch),CASES[0])
    return cfg,settings(cfg,arch)

def dialog(folder,public):
    from src.profiles_v2 import AtomicSimulator, disclose, QUESTIONS
    class Person(AtomicSimulator):
        def __init__(self):
            self.public=public
            self.answers={}
        def ask(self,topic,runtime):
            with runtime.lock:
                if topic in self.answers:
                    return dict(self.answers[topic], already_answered=True)
                runtime.consume("questions")
                idx=len(self.answers)+1
                prompt=dict(topic=topic,question=QUESTIONS[topic][0])
                save(folder/f"ask{idx}.json",prompt)
                target=folder/f"reply{idx}.json"
                while not target.exists():
                    runtime.check()
                    time.sleep(.25)
                value=read(target)
                self.public=disclose(self.public,topic,value)
                result=dict(prompt,answer=value,status="answered" if value is not None else "unknown")
                self.answers[topic]=result
                return result
    return Person()

def run(folder,client=None):
    from src.helsinki_runs import load_pilot_case,open_routing
    from src.experiments import PLANNERS,ToolRegistry,Runtime,Limits
    from src.schemas import parse_scenario
    from src.contracts import jsonable,digest
    from src.profiles_v2 import PublicProfile
    from src.experiment_contract import PlanningLimits,report_counts
    from src.architectures.sequential_pool import BranchLimits,Recovery
    from src.architectures.blackboard import Blackboard
    from src.temporal import ScheduleQuality
    from src.evaluator_v2 import EvaluatorV2
    from benchmark.hel20 import SHARE
    arch=read(folder/"job.json")["arch"]
    cfg,extra=config(arch)
    ds,reference=load_pilot_case(cfg,cfg["scenario"])
    req=parse_scenario(read(folder/"request.json"))
    for key in ("snapshot_id","origin_city","destination_city","start_date","end_date","adults","nights","currency","timezone"):
        if getattr(reference,key)!=getattr(req,key):raise ValueError("Запрос вне границ HEL20")
    public=PublicProfile(themes=tuple(req.preferences.interests))
    if req.id in read(MARK):
        public_row=read(ROOT/"evaluation/benchmark/hel20.json")[req.id]["public"]
        from src.profiles_v2 import History
        h=public_row.pop("history")
        public=PublicProfile(**{k:tuple(tuple(v) if isinstance(v,list) else v for v in x) if isinstance(x,list) else x for k,x in public_row.items()},
                             history=History(**{k:tuple(x) if isinstance(x,list) else x for k,x in h.items()}))
    public.check(req)
    rt=Runtime(folder.name,folder/"events.jsonl",Limits(**cfg["limits"]),read(ROOT/cfg["pricing"]))
    rt.batch_share=float(SHARE)
    rt.implementation_version=extra["implementation_version"]
    rt.parallel_domains=cfg["execution"]=="parallel_low_v1"
    rt.reservation_policy=extra.get("reservation_policy")
    rt.intent_submission=arch!="workflow"
    rt.branch_limits=(BranchLimits if arch=="workflow" else PlanningLimits)(**cfg["branching"])
    if arch=="workflow":rt.recovery=Recovery(**cfg["recovery"])
    rt.schedule_quality=ScheduleQuality(**cfg["schedule_quality"])
    routing,evidence=open_routing(ds,ROOT/cfg["graph_manifest"],folder/"routes.sqlite",access_path=ROOT/cfg["routing_access"])
    if client is None:
        from src.llm import OpenAIClient
        client=OpenAIClient(cfg["llm"],allow_api=True)
    rt.event("runner","run_start",mode=client.mode,architecture=arch)
    sim=dialog(folder,public)
    reg=ToolRegistry(ds.catalogs,req,rt,sim,routing=routing,route_evidence=evidence,
        alternative_limit=cfg["alternative_limit"],snapshot_policy=cfg["snapshot_feasibility_policy"],
        workflow_contract=cfg["workflow_contract"])
    save(folder/"manifest.json",dict(architecture=arch,mode=client.mode,model=cfg["llm"]["model"],
        snapshot_hash=digest(ds.catalogs),budget_usd=float(SHARE),benchmark=False))
    result=Blackboard(client,reg).run() if arch=="blackboard" else PLANNERS[arch]().run(client,reg)
    rt.event("runner","submission",submission=result)
    ev=EvaluatorV2(ds.catalogs,req,evidence,policy=cfg["snapshot_feasibility_policy"])
    sel=ev.select(result["plans"],reg.public_profile,reg.alternative_limit)
    rows=[sel["checks"][i] for i in sel["selected"]]
    save(folder/"evaluation.json",jsonable(dict(rows=rows,metrics={})))
    save(folder/"candidates.json",jsonable(dict(versions=[dict(workflow_state=result.get("workflow_state"))],
        submitted_plans=result["plans"],revealed=reg.revealed)))
    save(folder/"result.json",jsonable(dict(snapshot_plans=sel["final"],status=result["status"],
        explanation=result["explanation"],resources=dict(rt.summary(),**report_counts(sel,result["plans"])))))

if __name__=="__main__":
    folder=SESSIONS/sys.argv[1]
    if folder.resolve().parent!=SESSIONS.resolve():raise SystemExit(2)
    if sys.argv[2:]==["--verify"]:
        from src.offline import deny_network
        deny_network()
        replay(**read(folder/"job.json"))
    elif sys.argv[2:]==["--allow-api"] and read(folder/"job.json").get("confirmed") is True:
        try:run(folder)
        except Exception as exc:
            save(folder/"error.json",dict(error=type(exc).__name__))
            raise SystemExit(1)
    else:raise SystemExit(2)
