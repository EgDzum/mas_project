"""Resume a published design from a sealed live catalog; never import a verification."""
import json,shutil
from datetime import date,datetime,timedelta,timezone
from .common import load,save,session,funded
from .core.contracts import digest
from .core.planning import Draft,TransportDecision,StayDecision,Stop
from .loop import read,registry,Blackboard,ResearchClient,Dialog,PublicProfile,disclose,meter_routing,replay,check,jsonable
from .transitous import CREDIT

class DraftReview(Blackboard):
    """Continuation is scoped to the requested design, not another search."""
    def activate(self, role, budget):
        result=super().activate(role,budget)
        if self.reviewed():
            self.agenda.clear()
        return result

    def reviewed(self):
        return any(r["review"]["snapshot"] for r in self.receipts.values())

    def clarify(self, *, early=False):
        return False if self.reviewed() else super().clarify(early=early)

def decode(content):
    stops=[]
    for item in content["stops"]:
        values=dict(item,day=date.fromisoformat(item["day"]))
        for key in ("earliest","latest","depart_at"):
            if values[key]:values[key]=datetime.fromisoformat(values[key])
        stops.append(Stop(**values))
    return Draft(TransportDecision(**content["transport"]),StayDecision(**content["stay"]),tuple(stops),content["return_mode"])

def resume(parent,version,cap):
    print(CREDIT,flush=True)
    state=read(parent)
    old=load(parent/"final.json")
    if old["architecture"]!="blackboard" or old["seal"]!=state["seal"]:
        raise ValueError("Requires unchanged Blackboard catalog")
    now=datetime.now(timezone.utc)
    for group in state["catalogs"].values():
        for item in group["items"]:
            if not timedelta(0)<=now-datetime.fromisoformat(item["checked_at"])<timedelta(days=1):
                raise ValueError("Collect fresh evidence")
    events=[json.loads(line) for line in (parent/"events.jsonl").read_bytes().splitlines()]
    history=old["result"]["workflow_state"]["versions"]
    row,=[r for r in history if r["version"]==version]
    if not any(e["kind"]=="state_published" and e["actor"]=="logistics" and e["version"]==version and e["content"]==row["content"] for e in events):
        raise ValueError("Missing original decision")
    draft=decode(row["content"])
    request=old["request"]
    sim=Dialog(PublicProfile(),None)
    for topic,answer in old["answers"].items():
        sim.public=disclose(sim.public,topic,answer["answer"])
        sim.cache[topic]=answer
    job=session()
    print(job,flush=True)
    for file in [parent/"current.json",parent/"input.json",*parent.glob("catalog-*.json"),*parent.glob("rail-*.json"),*parent.glob("routes.sqlite*")]:
        shutil.copyfile(file,job/file.name)
    if (parent/"motis").exists():shutil.copytree(parent/"motis",job/"motis")
    for label in state.get("fintraffic",{}):shutil.copyfile(parent/(label+".json"),job/(label+".json"))
    read(job)
    save(job/"parent.json",dict(session=parent.name,version=version,seal=state["seal"],decision=digest(row)))
    with funded(job,cap,planning=True) as (llm,rt),meter_routing(rt):
        rt.split(extended=True)
        reg=registry(job,state,"blackboard",rt,request,sim)
        client=ResearchClient(llm,request["currency"],[],False,True)
        board=DraftReview(client,reg)
        board.session.facts.collect(events)
        board.session.versions[version]=draft
        from .core.event_contract import diagnose
        board.session.feedback[version]=dict(length=len(draft.stops),issues=diagnose(draft.stops,reg.request))
        board.session.history.append(row)
        board.versions.add(version)
        rt.counts["internal_candidates"]=len(history)
        for key,post in old["result"]["workflow_state"]["board"].items():
            if post["role"]=="verification":continue
            if post["role"]=="logistics" and version not in post["versions"]:continue
            if not any(e["kind"]=="board_publication" and e["result"]==post for e in events):
                raise ValueError("Missing original publication")
            if post["role"]=="logistics":
                post=dict(post,versions={version:post["versions"][version]},selected_versions=[version])
            else:
                board.offered.update(post["offers"])
                board.cards[post["role"]].update(post["offers"])
            slot="b"+str(len(board.handoffs)+1)
            board.handoffs[slot]=dict(post,handoff_id=slot,parents=list(board.handoffs),original_handoff_id=key)
        if board.missing():raise ValueError("Missing proposals")
        board.provenance[version]=board.sources(version,None,list(board.handoffs.values()))
        if not {"transport","stay","places"} <= {
            board.handoffs[item["handoff_id"]]["role"] for item in board.provenance[version].values()
        }:
            raise ValueError("Incomplete subject evidence for saved draft")
        board.agenda={}
        board.answers=old["result"]["workflow_state"]["answers"]
        rt.event("logistics","restore_design",source=parent.name,version=version,content=row["content"])
        rt.attempt_tool()
        rt.consume("tools")
        result=board.session.execute("schedule_state",dict(version=version,scope="complete"),"logistics")
        print(result.get("status"),result.get("diagnostic"),flush=True)
        role="verification" if version in board.session.pool else "logistics"
        board.wake(role,dict(version=version,recheck=result.get("diagnostic"),task="Check restored design. Repair specific failing stops using the saved parent if necessary. Only a fresh independent review counts."))
        out=jsonable(board.run())
        plans=out["plans"]
        checks=check(job,state,request,plans)
        if plans:
            out["planner_status"]=out["status"]
            out["status"]="conditional" if all(c["live"]["status"]=="conditional" for c in checks) else "unverified"
        save(job/"final.json",dict(architecture="blackboard",seal=state["seal"],request=request,answers=sim.cache,history=[],checks=checks,plans=plans,result=out))
    return job,replay(job)
