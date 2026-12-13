import os,subprocess,sys,uuid
import streamlit as st
from engine import (read,save,archive,HERE,SESSIONS,ROOT,MARK,NAMES,ARCH,events)
from views import inspector,itinerary,catalog
from editor import editor

from design import navigation,icon
st.set_page_config(page_title="Helsinki Studio",layout="wide",initial_sidebar_state="collapsed")
ss=st.session_state
cases=read(MARK)
if ss.pop("open_result",False):
    ss.source="Новый запуск · платно"
ss.setdefault("history",[])
page=navigation()

def process(d,flag):
    env=dict(os.environ,PYTHONUTF8="1",PYTHONIOENCODING="utf-8")
    env.pop("PYTHONPATH",None)
    if flag=="--verify":env.pop("OPENROUTER_API_KEY",None)
    with (d/"process.log").open("wb") as out:
        return subprocess.Popen([sys.executable,"-B",str(HERE/"engine.py"),d.name,flag],cwd=ROOT,
            stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.STDOUT,env=env)

def fresh():
    d=SESSIONS/uuid.uuid4().hex
    d.mkdir(parents=True)
    return d

def launch(arch,request,revision=None):
    if ss.get("process") and ss.process.poll() is None:
        st.warning("Уже выполняется запрос.")
        return
    d=fresh()
    save(d/"job.json",dict(arch=arch,confirmed=True))
    save(d/"request.json",request)
    if revision:save(d/"revision.json",revision)
    ss.folder=d
    ss.history.append(d)
    ss.process=process(d,"--allow-api")
    ss.open_result=True
    st.rerun()

def public_request():
    choice=st.radio("Формат",["Готовый сценарий","Свой запрос"],horizontal=True)
    if choice=="Готовый сценарий":
        code=st.selectbox("Запрос",list(cases),format_func=lambda x:"HEL"+x[-2:]+" · "+cases[x]["notes"][:65])
        request=cases[code]
        st.write(request["notes"])
        st.caption("Вместо исследовательского симулятора на вопросы отвечаете вы. Используется публичная часть профиля.")
    else:
        notes=st.text_area("Как вы хотите провести выходные?",placeholder="Например, посмотреть финский дизайн, пообедать в кафе и оставить вечер свободным.",max_chars=1500)
        themes=st.text_input("Интересы через запятую","design, history")
        a,b,c=st.columns(3)
        budget=a.number_input("Бюджет на двоих, €",1,100000,600)
        pace=b.selectbox("Темп",["moderate","relaxed","active"])
        walk=c.number_input("Ходьба в день, мин",1,1440,value=None,placeholder="Без лимита")
        offered={k:v["name"] for k,v in catalog()[0].items() if k.startswith("hel_place_")}
        required=st.multiselect("Обязательные посещения",list(offered),format_func=offered.get)
        a,b=st.columns(2)
        rest=a.number_input("Минимум сна, мин",0,1440,420)
        buffer=b.number_input("Запас до отправления, мин",0,360,20)
        st.caption("Оба дня включают посещения и питание. Остальные пожелания из текста передаются модели как предпочтения.")
        request=dict(next(iter(cases.values())),id="personal",budget_minor=int(budget)*100,notes=notes,
            preferences=dict(pace=pace,interests=[v.strip() for v in themes.split(",") if v.strip()]),
            constraints=dict(required_place_ids=required,max_walking_minutes_per_day=walk,
              min_departure_buffer_minutes=buffer,min_rest_minutes_per_night=rest,
              activities_on_both_dates=True,meals_on_both_dates=True,required_meals=[],min_visit_minutes_per_day=0))
    arch=st.selectbox("Планировщик",list(ARCH),format_func=ARCH.get)
    st.caption("DeepSeek Flash через OpenRouter  ·  лимит $0,05  ·  до 3 уточнений  ·  до 900 с вместе с ожиданием ответов")
    key=bool(os.getenv("OPENROUTER_API_KEY"))
    if not key:st.warning("Укажите OPENROUTER_API_KEY в окружении и перезапустите приложение.")
    ready=st.checkbox("Разрешаю отправить запрос и ответы в OpenRouter и оплатить один запуск до $0,05.")
    if st.button("Запустить планировщик",type="primary",disabled=not (key and ready)):
        from src.schemas import parse_scenario
        try:
            parse_scenario(request)
            if not request["notes"].strip():raise ValueError("Введите запрос.")
        except (ValueError,TypeError) as e:
            st.error(str(e))
            return
        launch(arch,request)

def answer(topic,request):
    if topic in ("breakfast","cancellation"):
        return st.radio("Ответ",[True,False],format_func=lambda b:"Да" if b else "Нет",horizontal=True)
    if topic in ("city_mode","intercity"):
        modes={"pedestrian":"Пешком","multimodal":"Общественный транспорт","auto":"Автомобиль","train":"Поезд","bus":"Автобус"}
        return st.selectbox("Ответ",["train","bus"] if topic=="intercity" else ["pedestrian","multimodal","auto"],format_func=modes.get)
    if topic in ("pace","walking"):
        lo,hi=st.slider("Минуты",0,720,(90,180),5)
        return [[lo,hi],[lo,hi]] if topic=="pace" else [lo,hi]
    if topic=="comfortable_minor":
        return st.number_input("Комфортная сумма, €",0,request["budget_minor"]//100-1,0)*100
    return st.text_input("Ответ",max_chars=90).strip() or None

@st.fragment(run_every=2)
def monitor(d):
    if ss.process.poll() is not None:
        st.rerun()
        return
    trace=events(d/"events.jsonl")
    st.caption(f"Событий {len(trace)}  ·  ответов модели {sum(e['kind']=='llm_response' for e in trace)}")
    labels=dict(pace="Сколько минут в день комфортно посвятить посещениям?",walking="Комфортная и нежелательная длительность ходьбы за поездку?",
        theme="Какую культурную тему предпочитаете?",cuisine="Какую кухню предпочитаете?",format="Какой формат питания предпочитаете?",
        city_mode="Как удобнее передвигаться по городу?",intercity="На чём поехать между городами?",
        comfortable_minor="Какая сумма комфортна в пределах бюджета?",breakfast="Важен включённый завтрак?",cancellation="Важна бесплатная отмена?")
    for i in range(1,4):
        ask=d/f"ask{i}.json"
        reply=d/f"reply{i}.json"
        if ask.exists() and not reply.exists():
            topic=read(ask)["topic"]
            st.subheader(labels[topic])
            with st.form(f"reply-{d.name}-{i}"):
                value=answer(topic,read(d/"request.json"))
                yes=st.form_submit_button("Ответить",type="primary")
                skip=st.form_submit_button("Без предпочтений")
                if yes or skip:
                    if yes and (value is None or topic=="walking" and value[0]>=value[1] or topic=="pace" and value[0][1]==0):
                        st.warning("Укажите ответ или выберите «Без предпочтений».")
                    else:
                        save(reply,None if skip else value)
                        st.rerun()
            return
    st.info("Планировщик работает. Оставайтесь на этой странице для уточнений.")

if page=="Research Dashboard":
    from dashboard import dashboard
    dashboard()
    st.stop()

# Keep context when switching sections, including after a visit to analytics.
with st.container(key="controls"):
    prev=ss.get("chosen",{})
    paid=ss.get("source",prev.get("mode","")).startswith("Новый")
    widths=[1.55,1,2.4,1.9,1,1.25] if not paid else [1.3,2,2]
    control=st.columns(widths,vertical_alignment="bottom")
    mode=control[0].selectbox("Режим",["Архив · бесплатно","Новый запуск · платно"],index=int(paid),key="source")
    paid=mode.startswith("Новый")
    if paid != (len(control)==3):
        ss.chosen=dict(prev,mode=mode)
        st.rerun()
    if not paid:
        split=control[1].selectbox("Выборка",["HEL20","HEL5"],index=int(prev.get("split")=="HEL5"),key="sample")
        ids=list(cases) if split=="HEL20" else [f"hel_test_{i:02}" for i in [3,5,12,11,19]]
        def position(values,key,fallback):
            return list(values).index(prev[key]) if prev.get(key) in values else fallback
        sid=control[2].selectbox("Сценарий",ids,index=position(ids,"sid",0),key="scenario_"+split,
            format_func=lambda x:"HEL"+x[-2:]+"  ·  "+cases[x]["notes"].split(".")[0])
        variants=list(ARCH if split=="HEL20" else NAMES)
        variant=control[3].selectbox("Архитектура",variants,index=position(variants,"variant",3),format_func=NAMES.get,key="architecture_"+split)
        reps=[1] if split=="HEL20" else [1,2,3]
        rep=control[4].selectbox("Повтор",reps,index=position(reps,"rep",0),disabled=len(reps)==1,format_func=lambda n:f"№ {n}",key="rep_"+split)
        ss.chosen=dict(mode=mode,split=split,sid=sid,variant=variant,rep=rep)
        folder=archive(sid,variant,rep)
        if not (folder/"complete.json").exists():
            st.warning("Артефакты отсутствуют. Распакуйте архив согласно README.")
            st.stop()
        with control[5].popover("Запрос",width="stretch"):
            st.write(cases[sid]["notes"])
            st.json(cases[sid]["constraints"],expanded=False)
            st.write("Ответы на уточнения")
            st.json(read(folder/"candidates.json").get("revealed",{}))
            if split=="HEL5" and rep==1 and variant in ARCH:st.caption("Первое наблюдение взято из HEL20.")
            if st.button("Проверить архив без сети",key="verify"):
                d=fresh()
                save(d/"job.json",dict(sid=sid,variant=variant,rep=rep))
                with st.spinner("Сверка артефактов и независимая оценка"):
                    code=process(d,"--verify").wait()
                if code:st.error("Проверка не прошла. Проверьте файлы и версию ядра.")
                else:st.success("Архив и результат независимой оценки совпадают.")
    else:
        folder=ss.get("folder")
        ss.chosen=dict(prev,mode=mode)
        if ss.history and ss.process.poll() is not None and folder:
            folder=control[1].selectbox("Мои версии",ss.history,index=len(ss.history)-1,
                format_func=lambda d:f"№ {ss.history.index(d)+1} · {ARCH[read(d/'job.json')['arch']]}")
        control[2].caption("OpenRouter  /  DeepSeek Flash  ·  до $0,05 за запуск")

if page=="Agent Inspector":
    if folder and (folder/"events.jsonl").exists():
        inspector(folder)
        if paid and ss.process.poll() is None:st.info("Для ответа на вопрос вернитесь в Travel Planner.")
    else:st.info("Откройте сохранённый запуск или начните поездку в Travel Planner.")
    st.stop()

if paid:
    if folder is None:
        st.title("Новая поездка")
        st.caption("Тампере → Хельсинки → Тампере · 19–20 декабря 2026 · двое взрослых")
        public_request()
        st.stop()
    st.write(NAMES[read(folder/"job.json")["arch"]])
    if ss.process.poll() is None:
        monitor(folder)
        st.stop()
    if st.button("Другой запрос"):
        del ss["folder"]
        st.rerun()
    if not (folder/"result.json").exists():
        fault=read(folder/"error.json")["error"] if (folder/"error.json").exists() else "worker"
        st.error(f"Остановка ({fault}). Проверьте ключ, Valhalla и конфигурацию. Автоматического повтора нет.")
        st.stop()
request=read(folder/"request.json")
revision=read(folder/"revision.json") if (folder/"revision.json").exists() else None
def edit(plan,index):
    arch=read(folder/"job.json")["arch"] if paid else variant
    editor(folder,plan,index,request,arch,catalog()[0],launch)
itinerary(folder,read(folder/"result.json"),request,edit)
if paid:
    with st.expander("Запрос, ограничения и ответы"):
        st.write(revision["brief"] if revision else request["notes"])
        st.json(request["constraints"],expanded=False)
        st.json(read(folder/"candidates.json").get("revealed",{}))
    if revision:
        with st.expander("Исходный маршрут · вариант "+str(revision["index"]+1)):
            for event in revision["plan"]["items"]:
                from stops import category,timing
                mark=" · запрошена замена" if event["id"] in revision["replace"] else ""
                st.text(f'{18+event["day"]} дек   {timing(event)}   {category(event)}   {event["label"]}{mark}')
