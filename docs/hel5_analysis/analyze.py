"""Read-only HEL5. Run python -B docs/hel5_analysis/analyze.py --replay"""
from pathlib import Path
import sys
OUT=Path(__file__).resolve().parent
sys.path.insert(0,str(OUT.parents[1]))
from benchmark.hel5 import *
from src.routing.store import RouteStore
from collections import Counter,defaultdict
from math import isclose,comb
from statistics import median
from hashlib import sha256
from itertools import product
def path(s,v,r):
    return (base.LIVE/f'{s}-{v}' if r==1 and v in base.ARCH else ROOT_RUN/name(s,v,r))/'full'

def table(file,rows):
    with (OUT/file).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for row in rows for k in row)))
        w.writeheader()
        w.writerows(rows)

def replay():
    assert jsonable(protocol())==read_json(LOCK)==read_json(ROOT_RUN/'protocol.json')
    assert set(name(*j) for j in jobs())=={x.name for x in ROOT_RUN.iterdir() if x.is_dir()}
    pairs=list(csv.DictReader((ROOT_RUN/'observations.csv').open(encoding='utf-8-sig')))
    assert len(pairs)==90
    checks=[]
    for s,v,r in product(sample(),ALL,(1,2,3)):
        d=path(s,v,r)
        old=r==1 and v in base.ARCH
        ev=base.inspect(base.LIVE,s,v,True) if old else inspect(ROOT_RUN,s,v,r,True)
        m=read_json(d/'manifest.json')
        pair,=[x for x in pairs if (x['scenario'],x['condition'],x['rep'])==(s,v,str(r))]
        assert pair['original']==str(old) and pair['status']==ev['status']
        for k,x in {**ev['metrics'],**ev['resources']}.items():
            if type(x) in (float,bool,int): assert pair[k]==str(x)
        for k in (1,5,10):
            utility=[sum(x['snapshot_utility']['components'][i][0] for i in 'CFHPEGM')/7 for x in ev['rows'][:k] if x['snapshot'] and not x['snapshot_duplicate']]
            best=max(utility,default=0) if ev['process']['eligible'] else 0
            assert isclose(best,ev['metrics'][f'SnapshotUtility@{k}']) and (best>=.70)==ev['metrics'][f'SnapshotSuccess@{k}']
        store=RouteStore(d/'routes.sqlite',read_only=True)
        for rid in store.ids(): assert store.get(rid).route_id==rid
        checks.append(dict(case=s,variant=v,rep=r,routes=len(store.ids()),complete=sha256((d/'complete.json').read_bytes()).hexdigest(),
                           **{k:digest(m[k]) for k in 'code_hash model pricing graph limits routing_access_hash snapshot_hash snapshot_manifest_hash cache_policy scoring_version quality_version pareto_version'.split()}))
    table('replay.csv',checks)
    print('Replay',len(checks),sum(x['routes'] for x in checks),{k:len({x[k] for x in checks}) for k in list(checks[0])[5:]})

if '--replay' in sys.argv: replay()
from copy import deepcopy
from src.profiles_v2 import disclose
from src.evaluator_v2 import EvaluatorV2
from src.utility_v2 import score

def extract():
 from src.checks.snapshot_feasibility import PILOT
 from datetime import datetime
 repairs=[];out=[];questions=[];plans=[];roles=[];diags=[];usage=Counter()
 for sid in sample():
  cfg,p=base.inputs(sid,'workflow')
  ds,req=base.load_pilot_case(cfg,sid)
  ev=EvaluatorV2(ds.catalogs,req,None,policy=PILOT)
  for a,rp in product('WSMBQV',(1,2,3)):
   i=sid[-2:]+'r'+str(rp)
   d=path(sid,ALL['WSMBQV'.index(a)],rp)
   report=read_json(d/'evaluation.json')
   raw=read_json(d/'result.json')
   E=journal(d)
   d=read_json(d/'candidates.json')
   r=report['resources']
   m=report['metrics']
   rows=report['rows']
   sel=d['selection_v2'] or {}
   valid=[x for x in sel.get('checks',[]) if x['snapshot']]
   def freeze(x):return tuple(map(freeze,x)) if isinstance(x,list) else x
   for x in valid:x['signature']=freeze(x['signature'])
   scores=[score(x['facts'],req,p.target,x['cost'])['lower'] for x in valid]
   def select(pub):
    checks=deepcopy(valid)
    for x in checks:x.update(ev.public_view(x,pub))
    return ev.select_reviews(list(range(len(checks))),checks,pub)['selected']
   pub=p.public
   old=initial=select(pub)
   def best(ids):return max([scores[j] for j in ids],default=0)
   q0=len(questions)
   for e in E:
    if e['kind']=='llm_response':
     usage[e['model'],e['provider_upstream'],e['usage'].get('reasoning_tokens')]+=1
    if e['kind']!='tool_result' or e['name']!='ask_user':continue
    reply=e['result']
    if reply.get('status') not in ('answered','unknown') or reply.get('already_answered'):continue
    t=reply['topic'];answer=reply['answer']
    new=disclose(pub,t,answer)
    after=select(new)
    delta=[round(ev.public_score(x['facts'],x['cost'],new)[1]-ev.public_score(x['facts'],x['cost'],pub)[1],8) for x in valid]
    questions.append(dict(i=i,a=a,seq=e['seq'],topic=t,reply=answer,updated=new!=pub,
      spread=len(set(delta))>1,order=after!=old,members=set(after)!=set(old),first=old[:1]!=after[:1],
      before=old,after=after,delta=best(after)-best(old),
      complete_before=sum(x['kind']=='schedule' and x['status']=='scheduled' and x['complete'] for x in E if x['seq']<e['seq']),
      schedules_after=sum(x['kind']=='schedule' for x in E if x['seq']>e['seq']),
      trigger=next((x['trigger'] for x in reversed(E[:e['seq']]) if x['kind']=='board_contrast'),None)))
    pub=new;old=after
   assert len(questions)-q0==r['questions'],(i,a,r['questions'],questions[q0:])
   assert [j for j,x in enumerate(sel.get('checks',[])) if x['snapshot']]==list(range(len(valid))) or not valid
   assert old==sel.get('selected',[]),(i,a,old,sel.get('selected'))
   assert abs(best(old)-m['SnapshotUtility@10'])<1e-8
   for role,t in r.get('mas_roles',{}).items():
    roles.append(dict(i=i,a=a,role=role,**t))
   for j,x in enumerate(rows):
    u=x['snapshot_utility'];q=x['quality'];f=x['facts']
    items=raw['snapshot_plans'][j]['items']
    plans.append(dict(i=i,a=a,rank=j+1,utility=u['lower'],upper=u['upper'],price=x['cost']/100,
      walking=x['walking'],visits=len(f['visits']),meals=len(f['meals']),transit=sum(z['mode']=='multimodal' for z in f['legs']),
      Q=q['Q'],night=q['N'],reserve=q['R'],wait=q['L'],terminal=max([y['seconds']/60 for y in q['gaps'] if y['kind']=='terminal_wait'] or [0]),
      repeats=len(set(f['visits']) & set(p.public.history.avoid_repeat)),
      conditions=','.join(sorted(set(y['code'] for y in x['conditions']))),
      **{k:v[0] for k,v in u['components'].items()}))
   schedules=[e for e in E if e['kind']=='schedule']
   errors=[e for e in schedules if e['diagnostic']]
   for e in errors:
    diag=e['diagnostic']
    diags.append(dict(i=i,a=a,seq=e['seq'],code=diag['code'],complete=e['complete'],status=e['status'],
                       detail=str(diag['observed'])[:120]))
   links={x['version']:x for x in E if x['kind']=='state_published'}
   assessed={x['version']:x for x in E if x['kind']=='state_calculated' and x['complete']}
   for v,x in assessed.items():
    if v not in links:continue
    parent=links[v]['change'].get('parent')
    if parent not in assessed:continue
    prior=assessed[parent]['state']
    if not prior.get('diagnostic'):continue
    repairs.append(dict(i=i,a=a,parent=parent,child=v,op=links[v]['operation'],conflict=prior['diagnostic']['code'],status=x['state']['status'],seq=x['seq']))
   reject=Counter(x['reason'] for x in sel.get('rejected',[]))
   trips=lambda xs:len({digest(x['signature']) for x in xs})
   def diff(k):return len({digest(x['signature'][k]) for x in rows})
   out.append(dict(i=i,a=a,status=report['status'],stop=raw['explanation'],success=int(m['SnapshotSuccess@10']),
    feasible=int(m['SnapshotFeasible@10']),top=int(m['SnapshotSuccess@1']),U=m['SnapshotUtility@10'],
    Q=m['SnapshotQuality@10'],div=m['SnapshotDiversity@10'],setdiv=m['SnapshotSetDiversity@10'],
    valid=len(valid),signatures=trips(valid),front=len(sel.get('frontier',[])),dom=reject['dominated'],dup=reject['duplicate'],
    final=len(rows),ticket=diff(0),hotel=len({x['signature'][1][0] for x in rows}),program=diff(2),food=diff(3),pace=diff(5),
    init=best(initial),pool=best(range(len(scores))),samepool=initial!=old,changed=set(initial)!=set(old),
    local_stops=sum(x['kind']=='assignment_stop' for x in E),
    verified=r.get('verified_versions'), repeated=sum(len(set(x['facts']['visits']))<len(x['facts']['visits']) for x in rows),
    few_meals=sum(any(sum(m[0]==day for m in x['facts']['meals'])<2 for day in (1,2)) for x in rows),
    conflict=len(errors),different=len(set(e['diagnostic']['code'] for e in errors)),
    diagnostics=','.join(dict.fromkeys(e['diagnostic']['code'] for e in errors)),
    subsequent=any(x['status']=='scheduled' and x['complete'] and x['seq']>e['seq'] for x in schedules for e in errors),
    first_sec=next(((datetime.fromisoformat(x['at'])-datetime.fromisoformat(E[0]['at'])).total_seconds() for x in schedules if x['complete'] and x['status']=='scheduled'),None),
    llm_time=sum(x.get('duration',0) or 0 for x in E if x['kind']=='llm_response'),
    **{k:r.get(k,0) for k in ('llm_calls llm_attempts input_tokens output_tokens cached_input_tokens questions tools tool_attempts invalid_tool_attempts errors valhalla_http_attempts seconds cost_usd reported_provider_cost_usd internal_candidates schedule_attempts compiler_attempts submitted_count unverified_drafts verified_versions redelegations board_conflicts candidate_checks recovery_rounds').split()}))
 for name,rows in [('repairs',repairs),('cases',out),('questions',questions),('plans',plans),('roles',roles),('diagnostics',diags)]:
  table(name+'.csv',rows)
 print(usage)
 return out,questions,plans,roles,diags

X,Y,Z,T,V=extract()

# Pair by scenario, not by individual generation.
codes='WSMBQV'
ids=[s[-2:] for s in sample()]
def subset(a,i='',first=1):
 return [x for x in X if x['a']==a and x['i'].startswith(i) and int(x['i'][-1])>=first]
def avg(xs,k):
 vals=[x[k] for x in xs if x[k]!=None]
 return mean(vals) if vals else None
def compare(a,b,k,first):
 vals={}
 for i in ids:
  left,right=[avg(subset(c,i,first),k) for c in (a,b)]
  if None not in (left,right):vals[i]=left-right
 ds=list(vals.values())
 n=len(ds)
 if not n:return dict(a=a,b=b,measure=k,first=first,n=0)
 boot=sorted(sum(v)/n for v in product(ds,repeat=n))
 observed=mean(ds)
 offsets=[mean([d*t for d,t in zip(ds,w)]) for w in product((-1,1),repeat=n)]
 return dict(a=a,b=b,measure=k,first=first,n=n,**vals,delta=observed,
             lo=boot[int(.025*len(boot))],hi=boot[int(.975*len(boot))],
             sign_p=sum(abs(x)>=abs(observed)-1e-10 for x in offsets)/len(offsets),
             wins=sum(x>1e-10 for x in ds),losses=sum(x< -1e-10 for x in ds),
             **(dict(omit_min=min((sum(ds)-x)/(n-1) for x in ds),omit_max=max((sum(ds)-x)/(n-1) for x in ds)) if n>1 else {}))
effects=[compare(a,b,k,r) for a,b in [*combinations(codes[:4],2),('B','Q'),('B','V')]
         for r in (1,2) for k in 'success feasible U Q final div setdiv valid questions cost_usd seconds llm_calls input_tokens output_tokens tool_attempts'.split()]
table('effects.csv',effects)
summary=[]
for a in codes:
 for r in (1,2):
  g=subset(a,first=r)
  summary.append(dict(a=a,first=r,n=len(g),**{k:avg(g,k) for k in 'success feasible top U Q div setdiv valid final questions seconds cost_usd llm_calls input_tokens output_tokens tool_attempts valhalla_http_attempts'.split()},
                      **{'HEL'+i:''.join('+' if x['success'] else '0' if x['feasible'] else '-' for x in subset(a,i,r)) for i in ids}))
table('summary.csv',summary)
svg=['<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="498" viewBox="0 0 1000 498"><rect width="100%" height="100%" fill="#f7fafc"/><g font-family="Segoe UI, sans-serif" fill="#133247">']
def label(x,y,t,size=17):
 svg.append(f'<text x="{x}" y="{y}" font-size="{size}">{t}</text>')
label(24,38,'HEL5   /   Три попытки для каждого сценария',25)
for j,i in enumerate(ids):label(282+124*j,86,'HEL'+i)
label(893,86,'Успехи')
for n,(a,title) in enumerate(zip(codes,['Fixed Workflow','Single Agent','Simple MAS','Blackboard','Без вопросов','Без верификатора'])):
 y=126+n*51
 if n==4:svg.append(f'<path d="M24 {y-30}H970" stroke="#9caebd"/>')
 label(24,y,title,19)
 label(900,y,str(sum(x['success'] for x in subset(a)))+'/15',18)
 for j,i in enumerate(ids):
  for t,x in enumerate(subset(a,i)):
   c='#00776a' if x['success'] else '#d89117' if x['feasible'] else '#b6c4d2'
   svg.append(f'<rect x="{270+124*j+30*t}" y="{y-20}" width="26" height="26" rx="4" fill="{c}"/>')
for x,c,t in [(24,'#00776a','Успех'),(166,'#d89117','Выполнимо, U < 0,70'),(468,'#b6c4d2','Нет выполнимого плана')]:
 svg.append(f'<rect x="{x}" y="419" width="16" height="16" rx="3" fill="{c}"/>')
 label(x+24,433,t)
label(24,473,'Слева направо r1, r2, r3. Для четырёх основных систем r1 взят из HEL20. Обе абляции полностью новые.',16)
(OUT/'matrix.svg').write_text(''.join(svg)+'</g></svg>',encoding='utf8')
