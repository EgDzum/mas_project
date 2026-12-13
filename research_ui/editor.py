import os
import streamlit as st
from engine import read,ARCH,MARK
from revision import revise
from stops import category,timing

@st.dialog("Перепланировать поездку",width="large")
def editor(folder,plan,index,request,arch,places,launch):
    row=read(folder/"evaluation.json")["rows"][index]
    st.caption(f'Вариант {index+1}  /  {row["cost"]/100:.2f} € на двоих  /  {row["walking"]:.0f} мин пешком')
    if st.session_state.get("process") and st.session_state.process.poll() is None:
        st.warning("Дождитесь завершения текущего запуска.")
        return
    c=request["constraints"]
    previous=read(folder/"revision.json") if (folder/"revision.json").exists() else {}
    original=previous.get("brief",request["notes"])
    selected={e["id"]:e for e in plan["items"] if e["type"] in ("meal","visit","transport","check_in")}
    def name(key):
        e=selected[key]
        title=places.get(e["reference_id"],{}).get("name") or e["label"]
        return f'{18+e["day"]} дек · {timing(e)} · {category(e)} · {title}'
    with st.form("revision_"+plan["id"]):
        changes=st.text_area("Что изменить?",placeholder="Например, заменить второй музей прогулкой и найти место для обеда ближе к отелю.",max_chars=1200)
        replace=st.multiselect("Для каких событий найти замену?",list(selected),format_func=name)
        a,b,d=st.columns(3)
        cap=request.get("budget_minor",request.get("budget_kopecks"))/100
        budget=a.number_input("Бюджет на двоих, €",1.0,100000.0,float(cap),step=10.)
        walking=b.number_input("Ходьба в день, мин",1,1440,value=c.get("max_walking_minutes_per_day"),placeholder="Без лимита")
        current=request["preferences"]["pace"]
        pace=d.selectbox("Темп",list(dict.fromkeys([current,"relaxed","moderate","active"])),
             format_func=lambda x:{"moderate":"Умеренный","active":"Активный","relaxed":"Спокойный"}.get(x,x))
        must=st.multiselect("Обязательно посетить",[k for k in places if k.startswith("hel_place_")],
                           default=c["required_place_ids"],format_func=lambda k:places[k]["name"])
        brief=st.text_area("Исходные пожелания · можно изменить",value=original,height=90)
        active=arch if arch in ARCH else "blackboard"
        choice=st.selectbox("Планировщик",list(ARCH),index=list(ARCH).index(active),format_func=ARCH.get)
        if arch not in ARCH:st.caption("Для новой версии доступна полная архитектура, без исследовательских абляций.")
        st.caption("Замены — пожелания. Бюджет, лимит ходьбы и обязательные места проверит валидатор. Исходный план сохранится.")
        has_key=bool(os.getenv("OPENROUTER_API_KEY"))
        if not has_key:st.warning("Для новой версии нужен OPENROUTER_API_KEY. Архив доступен бесплатно.")
        confirmed=st.checkbox("Разрешаю передачу выбранного маршрута и пожеланий в OpenRouter. Один запуск до $0,05.")
        submit=st.form_submit_button("Создать новую версию",type="primary",disabled=not has_key)
    if not submit:return
    if not confirmed:
        st.warning("Подтвердите оплату нового запуска.")
        return
    if any(selected[k]["reference_id"] in must for k in replace):
        st.error("Выбранное для замены место осталось в обязательных. Уберите его из одного списка.")
        return
    if not (changes.strip() or replace or brief!=original or budget!=cap or walking!=c.get("max_walking_minutes_per_day") or
            pace!=current or must!=c["required_place_ids"] or choice!=active):
        st.warning("Укажите хотя бы одно изменение.")
        return
    # Never inject simulated answers from a saved experiment.
    answers={} if folder.name=="full" else read(folder/"candidates.json").get("revealed",{})
    notes=brief.strip()+("\nИзменения с приоритетом: "+changes.strip() if changes.strip() else "")
    try:
        revised=revise(request,plan,notes=notes,budget=budget,pace=pace,walking=walking,
                       required=must,replace=replace,answers=answers)
    except ValueError as exc:
        st.error(str(exc))
        return
    launch(choice,revised,dict(source=folder.name if folder.name!="full" else folder.parent.name,
        index=index,plan=plan,brief=notes,cost=row["cost"],walking=row["walking"],replace=replace))
