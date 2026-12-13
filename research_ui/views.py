import streamlit as st
from engine import read,events,SNAP
from journey import trip
from design import icon,stats,frame,safejson
from engine import HERE
from html import escape

def money(n):
    return "—" if n is None else f"{n/100:,.2f} €"

@st.cache_data
def catalog():
    places={}
    for name in ("transport","places","food","stays","fares"):
        doc=read(SNAP/(name+".json"))
        for row in (doc if isinstance(doc,list) else doc["items"]):
            places[row["id"]]=row
    return places,{p["id"]:p for p in read(SNAP/"locations.json")}

def itinerary(folder,result,request,edit):
    plans=result["snapshot_plans"]
    ev=read(folder/"evaluation.json")
    archived=bool(ev["metrics"])
    if not plans:
        st.warning("В этом запуске нет итогового путешествия.")
        st.write(result["status"],str(result.get("explanation",""))[:300])
        st.caption("Ход работы и диагностика доступны в Agent Inspector.")
        return
    places,locations=catalog()
    rows=ev["rows"]
    key=str(folder)+"_plan"
    idx=st.session_state.setdefault(key,0)
    def select(i):
        st.session_state[key]=i
    heading,action=st.columns([5,1],vertical_alignment="center")
    heading.html(f'<div class="hero"><b>Тампере {icon("arrow-right")} Хельсинки</b><span>{icon("calendar-days")}19–20 декабря 2026</span><span>{icon("users")}2 взрослых</span></div>')
    if action.button("Перепланировать",key="replan",type="primary",width="stretch"):
        edit(plans[idx],idx)
    with st.container(key="options"):
        for i,r in enumerate(rows):
            if i%4==0:cols=st.columns(min(len(plans),4))
            label=f"**Вариант {i+1}   ·   {money(r['cost'])}**  "+chr(10)+f"{r['walking']:.0f} мин пешком   ·   Q {r['quality']['Q']:.2f}"
            u=r.get("snapshot_utility")
            if u:label+=f"   ·   U {u['lower']:.2f}–{u['upper']:.2f}"
            cols[i%4].button(label,key=f"alt{i}",type="primary" if i==idx else "secondary",width="stretch",
                on_click=select,args=(i,),help="Q — практическое качество, U — интервал персонализации")
    plan,row=plans[idx],rows[idx]
    stay=places.get(plan["selected_stay"]["reference_id"],{})
    cap=request.get("budget_minor",request.get("budget_kopecks"))
    st.html(f'<div class="hero"><span>{icon("bed-double")}{escape(stay.get("name",""))}</span><span>{icon("wallet")}Лимит {money(cap)}</span><span>Цены на двоих · ≈ оценка · Без подтверждения брони</span></div>')
    if (folder/"revision.json").exists():
        earlier=read(folder/"revision.json")
        if earlier.get("cost") is not None and row.get("cost") is not None:
            st.caption(f'Относительно исходного варианта {earlier["index"]+1} · {(row["cost"]-earlier["cost"])/100:+.2f} € · {row["walking"]-earlier["walking"]:+.0f} мин пешком')
    lines=row["snapshot_check"]["lines"]
    routes=trip(folder,plan,places,locations,lines)
    if len(plans)>1:
        with st.expander("Сравнить варианты  ·  "+str(len(plans))):
            st.dataframe([{"№":i+1,"Проживание":places.get(p["selected_stay"]["reference_id"],{}).get("name"),
                       "Бюджет":money(row.get("cost")),"Ходьба, мин":round(row.get("walking",0)),
                       "Q":round(row["quality"]["Q"],3),"Визиты":" · ".join(e["label"] for e in p["items"] if e["type"]=="visit")}
                      for i,(p,row) in enumerate(zip(plans,rows))],hide_index=True,width="stretch")
    with st.expander("Бюджет и источники"):
        cap=request.get("budget_minor",request.get("budget_kopecks"))
        if row["cost"] is not None and cap:
            st.progress(min(row["cost"]/cap,1.),text=f"{money(row['cost'])} из {money(cap)}")
        table=[]
        for x in lines:
            item=places.get(x.get("reference_id"),{})
            table.append({"Событие":x["label"],"Предложение":item.get("name",x.get("reference_id") or "Городской транспорт"),
                          "Кол-во":x.get("quantity"),"Сумма":money(x.get("cost_minor")),
                          "Основание":x.get("snapshot_price_basis"),"Источник":item.get("source_url")})
        st.dataframe(table,column_config={"Источник":st.column_config.LinkColumn(display_text="Открыть")},hide_index=True,width="stretch")
        st.caption("estimated_food — оценка питания. fixed_snapshot_quote — зафиксированная цена предложения. Ссылки ведут на внешние сайты только при открытии.")
    with st.expander("Проверка и доказательства маршрутов"):
        st.caption(result["status"]+" · "+("SnapshotSuccess@10 "+str(ev["metrics"].get("SnapshotSuccess@10")) if archived else "Сессия без скрытой оценки"))
        for r in routes.values():
            st.text(f"{r.origin_id} → {r.destination_id}")
            st.code(r.route_id,wrap_lines=True)
            if r.transit_segments:
                from src.contracts import jsonable
                st.json(jsonable(r.transit_segments),expanded=False)
        st.write("Snapshot",row["snapshot"],"Строгая проверка",row["strict"])
        st.json({k:row[k] for k in ("conditions","objectives","quality","snapshot_utility","snapshot_check","strict_check") if k in row},expanded=False)
    st.download_button("Скачать маршрут",data=__import__("json").dumps(plan,ensure_ascii=False,indent=2),file_name=plan["id"]+".json")

def inspector(folder):
    st.title("Agent Inspector")
    trace=events(folder/"events.jsonl")
    result=read(folder/"result.json") if (folder/"result.json").exists() else {}
    u=result.get("resources",{})
    stats([("cpu","Вызовы LLM",u.get("llm_calls","—")),("workflow","Инструменты",u.get("tools","—")),
           ("messages-square","Уточнения",u.get("questions","—")),("layers-3","Токены",f"{u['input_tokens']+u['output_tokens']:,}".replace(","," ") if "input_tokens" in u else "—"),
           ("timer","Время",f"{u['seconds']:.1f} с" if "seconds" in u else "—"),
           ("circle-dollar-sign","Стоимость",f"${u['cost_usd']:.5f}" if u.get("cost_usd") is not None else "—")])
    groups={"Взаимодействия":{"delegation","board_activation","board_publication","board_answer","board_contrast","handoff","proposal","verification_receipt","verification_report","assignment_stop","agent_stop","submission","stage"},
            "Конфликты и проверка":{"schedule","verification_receipt","verification_report","tool_rejected","agent_error","llm_error","candidate_review","board_conflict","pool_recovery","program_receipt"},
            "Сообщения модели":{"llm_request","llm_response"},"Инструменты":{"tool_call","tool_result"},"Все события":set()}
    import json
    feed=[]
    for e in trace:
        item={k:e[k] for k in ("kind","actor","seq","at","name","specialist","stage","status") if k in e}
        body={k:v for k,v in e.items() if k not in item and k not in ("raw","reasoning_details","provider_payload")}
        item["info"]=json.dumps(body,ensure_ascii=False,indent=2)[:2500]
        r=e.get("result")
        item["note"]=str(e.get("summary") or (r.get("summary") if isinstance(r,dict) else "") or e.get("diagnostic") or e.get("reply") or "")
        feed.append(item)
    template=(HERE/"trace.html").read_text("utf8")
    frame(template.replace("@GROUPS",safejson({k:list(v) for k,v in groups.items()})).replace("@EVENTS",safejson(feed)),"Журнал и связи","trace")
    st.caption(folder.parent.name if folder.name=="full" else folder.name)
    with st.expander("Ресурсы запуска"):
        st.json(u)
    if (folder/"candidates.json").exists():
        candidates=read(folder/"candidates.json")
        versions=candidates.get("versions",[])
        if versions:
            wf=versions[-1].get("workflow_state") or {}
            with st.expander("Состояние и решения специалистов"):
                for key,post in (wf.get("board") or wf.get("handoffs") or {}).items():
                    st.write(key,post.get("role"),post.get("summary",""))
                    st.json(post,expanded=False)
                st.json(wf,expanded=False)
    with st.expander("Подробный журнал и полные сообщения"):
        group=st.selectbox("События",groups.keys())
        actors=st.multiselect("Участники",sorted({e["actor"] for e in trace}))
        filtered=[e for e in trace if (not actors or e["actor"] in actors) and
                  (not groups[group] or e["kind"] in groups[group] or (group=="Взаимодействия" and e.get("name") in ("delegate","ask_user","return_proposal")))]
        if not filtered:
            st.info("Для выбранных условий событий нет.")
            return
        def label(e):
            return f"{e['seq']:03}   {e['actor']}    ·    {e['kind']}   {e.get('name') or e.get('specialist') or e.get('status') or ''}"
        st.caption(f"Выбрано {len(filtered)} из {len(trace)} записей")
        selected=filtered[st.selectbox("Запись журнала",range(len(filtered)),format_func=lambda i:label(filtered[i]))]
        st.caption(selected["at"])
        if selected["kind"]=="llm_response":
            st.json(selected.get("output",[]))
        elif selected["kind"]=="llm_request":
            st.json(selected.get("input",[]),expanded=1)
        else:st.json(selected,expanded=2)
        if selected["kind"].startswith("llm_"):
            st.caption("Отображены сообщения без служебного пакета провайдера.")
        st.dataframe([{"№":e["seq"],"Время UTC":e["at"][11:19],"Роль":e["actor"],"Событие":e["kind"],
                       "Действие":e.get("name") or e.get("specialist") or e.get("status") or ""} for e in filtered],hide_index=True,width="stretch")
