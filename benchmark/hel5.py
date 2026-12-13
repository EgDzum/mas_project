"""Pre-registered HEL20 extension. No generation by default."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
import csv
from decimal import Decimal
from itertools import combinations, product
import json
from pathlib import Path
import random
from statistics import mean
from uuid import uuid4

from benchmark import hel20 as base
from src.contracts import digest, jsonable, read_json, write_json
from src.experiments import ROOT
from src.architectures import blackboard as board, simple_mas as team

SPLIT = 'hel5-v1'
ROOT_RUN = ROOT/'runs'/SPLIT/'final'
LOCK = ROOT/'data/benchmark/hel5_protocol.json'
NQ, NV = 'no_questions', 'no_verifier'
ALL = (*base.ARCH, NQ, NV)
SHARE = base.SHARE
CAP = SHARE*70


def sample():
    requests = read_json(ROOT/'data/benchmark/hel20.json')
    public = {k:v['public'] for k,v in read_json(ROOT/'evaluation/benchmark/hel20.json').items()}
    ids = sorted(requests, key=lambda s:(requests[s]['budget_minor'], s))
    def features(s):
        c = requests[s]['constraints']
        return (bool(c['required_place_ids']), bool(c['max_walking_minutes_per_day']),
                bool(c['required_meals']), bool(c['min_visit_minutes_per_day']),
                requests[s]['preferences']['pace'], bool(public[s]['history']['visited']),
                bool(public[s]['themes']))
    def objective(group):
        distances = [sum(x!=y for x,y in zip(a,b))
                     for a,b in combinations(map(features,group),2)]
        return min(distances), sum(distances)
    # product order settles ties by ascending budget, then ID.
    return max(product(*(ids[j:j+4] for j in range(0,20,4))),key=objective)


def jobs():
    ids = list(sample())
    rng = random.Random(20261219)
    jobs = []
    for rep in (1,2,3):
        rng.shuffle(ids)
        for sid in ids:
            group = list(ALL if rep>1 else (NQ,NV))
            rng.shuffle(group)
            jobs.extend((sid, variant, rep) for variant in group)
    return jobs

def protocol():
    source = base.protocol()
    if source != read_json(ROOT/'data/benchmark/hel20_protocol.json') or source != read_json(base.LIVE/'protocol.json'):
        raise ValueError('Different HEL20 protocol')
    return dict(extension=SPLIT, source=digest(source), conditions=ALL, sample=sample(),
                runner=digest(Path(__file__).read_text(encoding="utf8")),
                jobs=jobs(), workers=4, share=str(SHARE), cap=str(CAP),
                original={f'{s}-{a}':digest(read_json(base.LIVE/f'{s}-{a}/full/complete.json'))
                          for s in sample() for a in base.ARCH})


class NoQuestions(board.Blackboard):
    def clarify(self, *, early=False):
        # Do not solicit an answer or fire answer-dependent transitions.
        return False

    def run(self):
        self.rt.event('runner','extension',condition=NQ)
        return super().run()


class ProgramOnly(board.Blackboard):
    def run(self):
        self.rt.event('runner','extension',condition=NV)
        return super().run()

    def activate(self, role, budget):
        if role != 'verification':
            return super().activate(role,budget)
        # Keep the existing admission/reserve and notification points. No verifier
        # model turn, tools, invented specialist message or verification receipt.
        triggers = self.agenda.pop(role)
        self.rt.event('runner','program_gate',triggers=triggers)
        reviewed = []
        for v, plan in self.session.pool.items():
            if v in self.receipts:
                continue
            self.rt.check()
            contributors = {self.handoffs[s['handoff_id']]['role'] for s in self.provenance[v].values()}
            if not team.DOMAINS.keys() <= contributors:
                raise ValueError('Missing subject evidence')
            result = self.session.review(v)
            receipt = dict(version=v, binding=team.binding(plan,self.request_hash,self.snapshot_hash,self.store),
                           review_seq=self.rt.events[-1]['seq'], review=result, source='program')
            self.rt.event('runner','program_receipt',**receipt)
            self.receipts[v] = receipt
            reviewed.append(v)
        # Invoke only the inherited post-check expansion and question logic.
        self.notify(dict(role=role, new_reviews=reviewed, conflicts=[]))


def program_chain(directory, manifest, store):
    """Replay non-agent approvals against the actual independent candidate checks."""
    from src.planning import PlanningSession
    events = journal(directory)
    details = read_json(directory/'candidates.json')
    state = details['versions'][-1]['workflow_state']
    posts, drafts, receipts, activations = {}, {}, {}, {}
    if manifest['implementation_version']!='blackboard_v1' or manifest['run_id']!=directory.parent.name:
        raise ValueError('Unexpected execution')
    if [(e['actor'],e['condition']) for e in events if e['kind']=='extension'] != [('runner',NV)]:
        raise ValueError('Missing ablation marker')
    gate = 0
    for n,e in enumerate(events,1):
        kind=e['kind']
        if (e['seq']!=n or e['run_id']!=manifest['run_id'] or e['actor']=='verification'
                or kind in ('delegation','specialist_result','verification_receipt')
                or e.get('name')=='review_candidate'):
            raise ValueError('Unexpected agent or ordering')
        if kind=='program_gate':
            if e['actor']!='runner':
                raise ValueError('Unexpected gate')
            gate=n
        if kind=='board_activation':
            gate=0
            if e['parents']!=list(posts) or e['actor'] not in (*team.DOMAINS,'logistics'):
                raise ValueError('Invalid board snapshot')
            activations[n]=e
        if kind=='board_publication':
            post=e['result']
            activation=activations.pop(e['parent_id'])
            if (post['parents']!=list(posts) or post['parents']!=activation['parents']
                    or post['role']!=e['actor'] or e['actor']!=activation['actor']
                    or post['handoff_id']!=f'b{len(posts)+1}'):
                raise ValueError('Invalid publication')
            posts[post['handoff_id']]=post
        if kind=='state_calculated' and e['state'].get('candidate'):
            drafts[e['version']]=e['state']['candidate']['payload']
        if kind!='program_receipt':
            continue
        v=e['version']
        plan=drafts[v]
        check=events[n-2]
        if (not gate or v in receipts or e['actor']!='runner' or e['source']!='program' or check['kind']!='candidate_review'
                or check['actor']!='planning' or check['version']!=v or e['review_seq']!=n-1
                or team.binding(plan,manifest['request_hash'],manifest['snapshot_hash'],store)!=e['binding']):
            raise ValueError('Invalid program receipt')
        c=check['check']
        expected=dict(**PlanningSession.summary(c),conditions=sorted({x['code'] for x in c.get('conditions',[])}),
                      violations=c.get('snapshot_check',{}).get('violations',[])[:3])
        if e['review']!=expected:
            raise ValueError('Changed software review')
        published=[p['versions'][v] for p in posts.values() if p['role']=='logistics' and v in p['versions']]
        if not published:
            raise ValueError('Missing logistics publication')
        sources=published[-1]['sources']
        authors=set()
        for key,source in sources.items():
            h=posts[source['handoff_id']]
            if key not in h['offers'] or any(h['offers'][key].get(k)!=x for k,x in source.items() if k!='handoff_id'):
                raise ValueError('Missing published offer')
            authors.add(h['role'])
        if not team.DOMAINS.keys() <= authors:
            raise ValueError('Missing contributor')
        receipts[v]={k:e[k] for k in ('version','binding','review_seq','review','source')}
    submitted=[drafts[v] for v in receipts]
    if (posts!=state['board'] or receipts!=state['receipts'] or list(receipts)!=state['submitted_versions']
            or submitted!=details['submitted_plans'] or details['selection_v2'] is None):
        raise ValueError('Unbound submission')
    for v,row in zip(receipts,details['selection_v2']['checks'],strict=True):
        if any(receipts[v]['review'].get(k)!=row.get(k) for k in ('strict','snapshot','status','cost','walking')):
            raise ValueError('Check inconsistent with final validation')
    result=read_json(directory/'result.json')
    if any(x not in submitted for x in result['plans']+result['snapshot_plans']):
        raise ValueError('Unbound final plan')


def journal(path):
    return [json.loads(x) for x in (path/'events.jsonl').read_bytes().splitlines()]


@contextmanager
def isolated(variant, *, replay=False):
    """Only for a single job in a dedicated process, never shared across threads."""
    if variant in base.ARCH:
        yield
        return
    cls={NQ:NoQuestions,NV:ProgramOnly}[variant]
    original, verifier = board.Blackboard, team.verify_receipts
    try:
        if not replay:
            board.Blackboard=cls
        elif variant==NV:
            team.verify_receipts=program_chain
        yield
    finally:
        board.Blackboard,team.verify_receipts=original,verifier


def name(s,v,r):
    return f'{SPLIT}-{s}-{v}-r{r}'


def inspect(root,s,v,r,paid):
    path=root/name(s,v,r)/'full'
    arch=v if v in base.ARCH else 'blackboard'
    cfg,p=base.inputs(s,arch)
    m=read_json(path/'manifest.json')
    expected=dict(scenario_id=s,architecture=arch,run_id=path.parent.name,mode='real' if paid else 'test',
                  experiment_contract=base.HEL20,code_hash=base.CODE,batch_share_usd=float(SHARE),
                  scoring_version=base.FREEZE['scoring_version'],quality_version=base.FREEZE['quality_version'],
                  pareto_version=base.FREEZE['pareto_version'],pricing=read_json(ROOT/cfg['pricing']))
    if any(m.get(k)!=x for k,x in expected.items()):
        raise ValueError('Condition mismatch')
    events=journal(path)
    if [x['condition'] for x in events if x['kind']=='extension']!=([v] if v in (NQ,NV) else []):
        raise ValueError('Incorrect variant label')
    if v!=NV and any(x['kind'] in ('program_gate','program_receipt') for x in events):
        raise ValueError('Unexpected automatic review')
    with isolated(v,replay=True):
        ev=base.replay_helsinki_run(path,cfg,p)
    if ev!=read_json(path/'evaluation.json'):
        raise ValueError('Replay mismatch')
    res=ev['resources']
    if v==NQ and (res['questions'] or any(x.get('name')=='ask_user' or x['kind']=='board_answer' for x in events)
                  or read_json(path/'candidates.json')['revealed']):
        raise ValueError('Unexpected clarification')
    if paid and (not res['usage_complete'] or not res['token_usage_complete'] or res['cost_usd'] is None
                 or Decimal(str(res['cost_usd']))>SHARE):
        raise ValueError('Check billing before continuing')
    return ev


def run_job(root,s,v,r,paid):
    if (s,v,r) not in jobs():
        raise ValueError('Unregistered job')
    arch=v if v in base.ARCH else 'blackboard'
    cfg,p=base.inputs(s,arch)
    job=root/name(s,v,r)
    job.mkdir(exist_ok=False)
    if paid:
        from src.llm import OpenAIClient
        client=OpenAIClient(cfg['llm'],allow_api=True)
        client.batch_share=float(SHARE)
    else:
        client=base.OfflineBoundary()
    with isolated(v):
        base.persist_helsinki_run(job/'full',cfg,arch,s,client,p,pricing=read_json(ROOT/cfg['pricing']),run_id=job.name)
    if not paid and not client.reached:
        raise RuntimeError('Planner did not reach LLM boundary')
    ev=inspect(root,s,v,r,paid)
    return job.name,ev['status'],ev['resources']['cost_usd']

def originals():
    return {(s,a,1):base.inspect(base.LIVE,s,a,True) for s in sample() for a in base.ARCH}


def collect(root,paid,prior):
    if not paid:
        for j in jobs():
            inspect(root,*j,False)
        write_json(root/'rehearsal.json',dict(offline=True,replayed=70,new_cost_usd=0))
        return
    rows=[]
    for s in sample():
        for v in ALL:
            for r in (1,2,3):
                key=s,v,r
                old=key in prior
                ev=prior[key] if old else inspect(root,*key,True)
                rows.append(dict(scenario=s,condition=v,rep=r,original=old,status=ev['status'],
                                 **ev['metrics'],**{k:x for k,x in ev['resources'].items() if type(x) in (float,int,bool)}))
    with (root/'observations.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=sorted(set().union(*(row.keys() for row in rows))))
        writer.writeheader()
        writer.writerows(rows)
    metrics=['SnapshotSuccess@10','SnapshotFeasible@10','SnapshotUtility@10','SnapshotDistinct@10',
             'SnapshotQuality@10','SnapshotDiversity@10','questions','llm_attempts','input_tokens',
             'output_tokens','tool_attempts','seconds','cost_usd']
    summary={}
    for v in ALL:
        group=[x for x in rows if x['condition']==v]
        hits={s:sum(x[metrics[0]] for x in group if x['scenario']==s) for s in sample()}
        summary[v]=dict(successes=hits,mixed=sum(0<h<3 for h in hits.values()),n=15,
                        rate=mean(hits.values())/3,majority=sum(h>=2 for h in hits.values()),
                        new_cost_usd=sum(x['cost_usd'] for x in group if not x['original']))
    paired=[]
    for v in (NQ,NV):
        for start in (1,2):
            for m in metrics:
                def cell(s,a):
                    xs=[x[m] for x in rows if x['scenario']==s and x['condition']==a
                        and x['rep']>=start and x.get(m) is not None]
                    return mean(xs) if xs else None
                diffs={}
                for s in sample():
                    left,right=cell(s,'blackboard'),cell(s,v)
                    if None not in (left,right):
                        diffs[s]=left-right
                paired.append(dict(full_minus=v,from_rep=start,metric=m,deltas=diffs,n=len(diffs),
                                   mean=mean(diffs.values()) if diffs else None))
    write_json(root/'analysis.json',dict(conditions=summary,paired=paired,
               new_cost_usd=sum(x['cost_usd'] for x in rows if not x['original'])))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['plan','preflight','rehearse','run','collect'],nargs='?',default='plan')
    parser.add_argument('--allow-api',action='store_true')
    parser.add_argument('--budget-usd',type=Decimal)
    parser.add_argument('--resume',action='store_true')
    args=parser.parse_args()
    paid=args.action=='run'
    if paid and (not args.allow_api or args.budget_usd!=CAP):
        parser.error('Paid series requires --allow-api --budget-usd 3.50')
    if not paid and (args.allow_api or args.budget_usd is not None or args.resume):
        parser.error('Authorization and resume only apply to run')
    spec=jsonable(protocol())
    if spec!=read_json(LOCK):
        raise ValueError('Different extension protocol')
    print(sample(), '40 repeats + 30 ablations, maximum token cost USD 1.96, reserve USD',CAP,flush=True)
    if args.action=='plan':
        return
    if args.action=='preflight':
        checks=base.preflight()
        print('Provider controls:',list(checks),'key present:',checks['workflow']['key_present'])
        return
    prior=originals()
    print(len(prior),'originals independently replayed',flush=True)
    if args.action=='collect':
        if read_json(ROOT_RUN/'protocol.json')!=spec:
            raise ValueError('Different series')
        collect(ROOT_RUN,True,prior)
        return
    root=ROOT_RUN if paid else ROOT_RUN.parent/('offline-'+uuid4().hex)
    ready=base.preflight(require_key=True) if paid else {}
    if args.resume:
        if read_json(root/'protocol.json')!=spec:
            raise ValueError('Different series')
    else:
        root.mkdir(parents=True,exist_ok=False)
        write_json(root/'protocol.json',spec)
    write_json(root/('preflight-'+uuid4().hex+'.json'),ready)
    print(root,flush=True)
    pending=[]
    for job in jobs():
        if (root/name(*job)).exists():
            inspect(root,*job,paid)
        else:
            pending.append(job)
    with ProcessPoolExecutor(max_workers=4) as executor:
        for i in range(0,len(pending),4):
            group=[executor.submit(run_job,root,*job,paid) for job in pending[i:i+4]]
            for f in group:
                print(*f.result(),flush=True)
    collect(root,paid,prior)
    print('70 new runs replayed' if paid else '70 offline boundary checks, no generations')


if __name__=='__main__':
    main()
