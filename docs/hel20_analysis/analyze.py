"""Read-only HEL20 replay and paired analysis. Run from repository root."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from benchmark.hel20 import *
from collections import Counter,defaultdict
from statistics import median
import json
def get(s,a,f="evaluation"):
 return read_json(LIVE/f"hel_test_{s:02}-{arch[a]}"/"full"/(f+".json"))
arch=dict(zip("WSMB",ARCH))
def events(s,a):
 return [json.loads(x) for x in (LIVE/f"hel_test_{s:02}-{arch[a]}"/"full/events.jsonl").read_bytes().splitlines()]


from itertools import combinations
from math import comb,isclose,sqrt
from src.profiles_v2 import disclose
from src.evaluator_v2 import EvaluatorV2
from src.routing.evidence import RouteEvidence
from src.routing.store import RouteStore
from src.routing.locations import LocationCatalog
from src.utility_v2 import score
OUT=Path(__file__).parent
def table(name,rows):
 with (OUT/name).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
  w.writeheader();w.writerows(rows)

def replay():
 assert protocol()==read_json(LIVE/'protocol.json')==read_json(ROOT/'data/benchmark/hel20_protocol.json')
 assert {x.name for x in LIVE.iterdir() if x.is_dir()}=={s+'-'+a for s,a in jobs()}
 pairs=list(csv.DictReader((LIVE/'paired.csv').open(encoding='utf-8-sig')))
 assert len(pairs)==len({(r['scenario'],r['architecture']) for r in pairs})==80
 fields='code_hash model pricing graph limits routing_access_hash snapshot_hash snapshot_manifest_hash cache_policy scoring_version quality_version pareto_version implementation_version configuration_hash branching'.split()
 rows=[];cfgs=defaultdict(set)
 for sid,a in jobs():
  ev=inspect(LIVE,sid,a,True)
  d=LIVE/f'{sid}-{a}'/'full'
  m=read_json(d/'manifest.json')
  for k in fields:cfgs[k].add(digest(m[k]))
  pair,=[r for r in pairs if r['scenario']==sid and r['architecture']==a]
  r=ev['resources'];met=ev['metrics']
  for k,v in {**met,**r}.items():
   if not isinstance(v,(dict,list)):assert pair[k]==('' if v is None else str(v)),(sid,a,k)
  assert len(ev['rows'])==met['SnapshotDistinct@10']
  for k in (1,5,10):
   u=[sum(x['snapshot_utility']['components'][i][0] for i in 'CFHPEGM')/7 for x in ev['rows'][:k] if x['snapshot'] and not x['snapshot_duplicate']]
   best=max(u,default=0) if ev['process']['eligible'] else 0
   assert isclose(best,met[f'SnapshotUtility@{k}']) and (best>=.70)==met[f'SnapshotSuccess@{k}']
  store=RouteStore(d/'routes.sqlite',read_only=True)
  for rid in store.ids(): assert store.get(rid).route_id==rid
  rows.append(dict(id=sid,architecture=a,routes=len(store.ids()),complete=sha256((d/'complete.json').read_bytes()).hexdigest(),replayed=True))
  if len(rows)%10==0:print(len(rows),flush=True)
 table('replay.csv',rows)
 print('hashes', {k:len(v) for k,v in cfgs.items()})
 print(sum(r['routes'] for r in rows))
if __name__=='__main__' and '--replay' in sys.argv:replay()

def extract():
 from copy import deepcopy
 from src.checks.snapshot_feasibility import PILOT
 from src.profiles_v2 import QUESTIONS
 from datetime import datetime
 repairs=[];out=[];questions=[];plans=[];roles=[];diags=[];usage=Counter()
 for i in range(1,21):
  sid=f'hel_test_{i:02}'
  cfg,p=inputs(sid,'workflow')
  ds,req=load_pilot_case(cfg,sid)
  ev=EvaluatorV2(ds.catalogs,req,None,policy=PILOT)
  for a in arch:
   report=get(i,a)
   raw=get(i,a,'result')
   E=events(i,a)
   d=get(i,a,'candidates')
   first=json.dumps(next(x['input'] for x in E if x['kind']=='llm_request'),ensure_ascii=False)
   if req.notes[:24] not in first or sid not in first:print('check request',sid,a)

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
    base=assessed[parent]['state']
    if not base.get('diagnostic'):continue
    repairs.append(dict(i=i,a=a,parent=parent,child=v,op=links[v]['operation'],conflict=base['diagnostic']['code'],status=x['state']['status'],seq=x['seq']))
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
if __name__=='__main__': X,Y,Z,T,V=extract()

def sign(w,l):
 n=w+l
 return min(1.,2*sum(comb(n,k) for k in range(min(w,l)+1))/2**n)

def wilson(p,n=20):
 z=1.959964
 return tuple((p+z*z/(2*n)+t*z*sqrt(p*(1-p)/n+z*z/(4*n*n)))/(1+z*z/n) for t in [-1,1])

def omnibus(mat):
 # Conditional randomisation, same ordering as Cochran Q at fixed row totals.
 obs=sum(sum(c)**2 for c in zip(*mat))
 states=Counter({(0,0,0,0):1})
 for row in mat:
  nex=Counter()
  for g in combinations(range(4),sum(row)):
   for state,n in states.items():nex[tuple(v+(i in g) for i,v in enumerate(state))]+=n
  states=nex
 tot=sum(map(sum,mat))
 return (3*(4*obs-tot**2)/(4*tot-sum(sum(r)**2 for r in mat)),
         sum(n for s,n in states.items() if sum(v*v for v in s)>=obs)/sum(states.values()))

def holm(rows):
 high=0
 for j,row in enumerate(sorted(rows,key=lambda r:r['p'])):
  high=max(high,min(1,row['p']*(len(rows)-j)))
  row['holm']=high

def stats(X):
 def vals(a,k):return [r[k] for r in X if r['a']==a]
 for k in ('success','feasible'):
  print(k,omnibus(list(zip(*(vals(a,k) for a in arch)))))
  print([tuple(round(x,3) for x in wilson(mean(vals(a,k)))) for a in arch])
 rng=random.Random(437)
 draws={};rows=[]
 for k in ('success','feasible','U','Q','div','final','signatures','questions','seconds','cost_usd','llm_calls','input_tokens','tool_attempts','valhalla_http_attempts'):
  for b,a in combinations(arch,2):
   dif=[x-y for x,y in zip(vals(a,k),vals(b,k)) if None not in (x,y)]
   n=len(dif)
   if not n:continue
   if n not in draws:draws[n]=[rng.choices(range(n),k=n) for _ in range(20000)]
   bs=sorted(sum(map(dif.__getitem__,draw))/n for draw in draws[n])
   w,l=sum(v>0 for v in dif),sum(v<0 for v in dif)
   rows.append(dict(metric=k,comparison=a+'-'+b,n=n,mean_delta=mean(dif),low=bs[499],high=bs[19499],
                    positive=w,negative=l,ties=n-w-l,p=sign(w,l)))
 for primary in (True,False):holm([r for r in rows if (r['metric']=='success')==primary])
 table('paired_effects.csv',rows)
if __name__=='__main__':stats(X)

def charts(X):
 names=['Fixed Workflow','Single Agent','Simple MAS','Blackboard MAS']
 dark='#162F47'
 def begin(h,title):
  svg[:]=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 920 {h}" width="920" height="{h}" font-family="Segoe UI,Arial,sans-serif"><rect width="100%" height="100%" fill="white"/>']
  txt(28,38,title,23)
 def txt(x,y,s,size=15,color=dark,anchor='start'):
  svg.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" fill="{color}">{s}</text>')
 def rect(x,y,w,h,c):svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" fill="{c}"/>')
 def save(name):(OUT/(name+'.svg')).write_text(''.join(svg)+'</svg>',encoding='utf8')
 svg=[]
 def col(a,k):return [r[k] for r in X if r['a']==a]
 begin(376,'HEL20   /   Доля успешных сценариев и 95% интервалы Уилсона')
 for v in range(0,101,20):
  x=215+v*5
  rect(x,82,2,235,'#CC6433' if v==80 else '#d5e0e6')
  txt(x,72,str(v)+'%',14,anchor='middle')
 for j,a in enumerate(arch):
  y=110+j*58;p=mean(col(a,'success'));lo,hi=wilson(p)
  txt(28,y+6,names[j],17)
  rect(215+500*lo,y-2,500*(hi-lo),4,'#12817d')
  svg.append(f'<circle cx="{215+500*p}" cy="{y}" r="9" fill="{dark}"/>')
  txt(745,y+6,f'{int(p*100)}%   ({lo:.1%}–{hi:.1%})')
 txt(28,350,'20 сценариев на архитектуру. Оранжевая линия — ориентир паспорта 80%.',16)
 save('success')
 titles=['Живопись','Современное искусство','История города','Рынок и еда','Oodi','Наука','Растения и транспорт','Море','Рождество','Дизайн','Исторические дома','Искусство без повторов','Трамваи','Обеды и прогулки','Фотография','Библиотеки','Театр','Природа','Музейный марафон','Тишина']
 begin(858,'Итоги 80 запусков   /   нижняя граница полезности')
 for j,n in enumerate(names):txt(343+151*j,78,n,16,anchor='middle')
 for i,title in enumerate(titles,1):
  y=57+35*i
  txt(25,y+21,f'{i:02}   {title}')
  for j,a in enumerate(arch):
   r=next(r for r in X if (r['i'],r['a'])==(i,a))
   rect(272+j*151,y,142,31,'#116f6b' if r['success'] else '#ffcf90' if r['feasible'] else '#e4ebf0')
   txt(343+j*151,y+21,(f"{r['U']:.3f}" if r['feasible'] else '—')+(' *' if r['status']=='resource_limit' else ''),16,'white' if r['success'] else dark,'middle')
 txt(25,809,'Бирюзовый — успех, оранжевый — ниже порога 0,70, серый — нет плана. * Остановка по лимиту.')
 txt(25,836,'Значения округлены после проверки порога. Строка соответствует одному парному блоку.')
 save('matrix')
 begin(405,'От поданных путешествий до персонального выбора')
 for j,(k,title) in enumerate(zip(['valid','front','final'],['Подано','На фронте','В выдаче'])):
  x=195+235*j
  txt(x,77,title,17)
  for n,a in enumerate(arch):
   y=108+61*n
   if not j:txt(24,y+18,names[n])
   count=sum(col(a,k))
   rect(x,y,3*count,23,['#668499','#247586','#138270'][j]);txt(x+3*count+8,y+18,count)
 txt(24,370,'Суммы по 20 сценариям. Фронт до дедупликации. Разные варианты одного запроса зависимы.')
 save('funnel')
 begin(425,'Практическое качество   /   106 итоговых поездок')
 for j,(k,title) in enumerate([('wait','Наибольший разрыв, мин'),('Q','Качество Q')]):
  x=190+j*365
  txt(x,80,title,16)
  for t in (0,.25,.5,.75,1):
   rect(x+300*t,105,1,235,'#cad9df')
   txt(x+300*t,361,round(t*(600 if not j else 1),2),13,anchor='middle')
  for n,a in enumerate(arch):
   y=137+56*n
   if not j:txt(24,y+4,names[n])
   rows=[z for z in Z if z['a']==a]
   for m,z in enumerate(sorted(rows,key=lambda z:z[k])):
    cx=x+300*z[k]/(600 if not j else 1)
    cy=y+((m%7)-3)*5
    color='#12756f' if z['utility']>=.7 else '#ca641a'
    svg.append(f'<circle cx="{cx}" cy="{cy}" r="3.9" opacity=".8" fill="{color}"/>')
 txt(25,399,'Точка — отдельный план. Бирюзовый — U ≥ 0,70. Точки с одинаковыми значениями перекрываются.')
 save('quality')
if __name__=='__main__':charts(X)

def examples():
 from datetime import datetime
 docs=['# Четыре поездки из итоговой выдачи','Показательные случаи выбраны после анализа. Везде приведён первый вариант в публичном порядке. Суммы в евро на двоих учитывают политику snapshot. Время местное, отображение до секунды. Между событиями возможны незаполненные промежутки. Ссылка в названии ведёт на источник каталога, проверка доступности сегодня не проводилась. Короткий код пути — начало route_id из route_index.json соответствующего запуска.']
 for i,a,title in [(13,'W','Fixed Workflow · успех с плохой ночью'),(17,'S','Single Agent · ответ о междугороднем транспорте'),(2,'M','Simple MAS · корректировка ужина'),(8,'B','Blackboard MAS · отмена или короткая прогулка')]:
  sid=f'hel_test_{i:02}';ds,_=load_pilot_case(inputs(sid,arch[a])[0],sid)
  index={x.id:x for c in ds.catalogs.values() for x in c.items}
  row=get(i,a)['rows'][0];trip=get(i,a,'result')['snapshot_plans'][0]
  q=row['quality'];f=row['facts'];stay=index[f['stay']]
  docs.extend([f'## {title}',f"**{sid}-{arch[a]}** · {stay.name} · {row['cost']/100:.2f} € · ходьба {row['walking']:.1f} мин · U {row['snapshot_utility']['lower']:.4f} · Q {q['Q']:.3f} · L {q['L']:.1f} мин.",
  '| Декабрь | Интервал | Событие | ID или путь | Сумма, € |\n|---|---|---|---|---:|'])
  legs={x['route_id']:x for x in f['legs']}
  rows=[];total=0
  for x in trip['items']:
   ref=x['reference_id'];kind=x['type'];obj=index.get(ref)
   label=x['label'];price='';key=ref
   if kind=='transfer':
    leg=legs[ref];key=ref[:18]
    label=('Пешком' if leg['mode']=='pedestrian' else leg['mode']+' '+','.join(map(str,leg['lines'])))+f" · {leg['walking_seconds']/60:.1f} мин ходьбы"
   elif obj:
    label=obj.name
    if obj.source.source_url and '?' not in obj.source.source_url:
     label='['+label+']('+obj.source.source_url+')'
    if kind in ('check_in','check_out','rest'):label={'check_in':'Заселение','check_out':'Выезд','rest':'Отдых'}[kind]+' · '+label
    if kind in ('transport','visit','meal','check_in'):
     amount=obj.price.amount_kopecks*(1 if kind=='check_in' else 2)
     price=f'{amount/100:.2f}';total+=amount
   start,end=map(datetime.fromisoformat,(x['start_at'],x['end_at']))
   rows.append(f"| {start.day} | {start:%H:%M:%S}–{end:%H:%M:%S}"+(' (+1)' if start.day!=end.day else '')+f" | {label} | {key} | {price} |")
  docs.append('\n'.join(rows))
  docs.append(f"Сумма строк каталога {total/100:.2f} €. Разница с расчётом за поездку {(row['cost']-total)/100:.2f} € приходится на городской транспорт. Питание оценочное. Номер учтён один раз.")
 (OUT/'trips.md').write_text('\n\n'.join(docs)+'\n',encoding='utf8')
if __name__=='__main__':examples()
