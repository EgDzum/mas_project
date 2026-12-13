from engine import ROOT,CODES
import pandas as pd
import streamlit as st
from plots import comparison,matrix

METRICS={"success":"SnapshotSuccess@10","feasible":"SnapshotFeasible@10","Q":"Практическое качество Q",
         "U":"Персонализация U","final":"Альтернативы","questions":"Уточнения","seconds":"Время, с",
         "cost_usd":"Стоимость, USD","llm_calls":"Вызовы LLM","input_tokens":"Входные токены","output_tokens":"Выходные токены"}

def dashboard():
    left,right=st.columns([1.5,1],vertical_alignment="center")
    key=right.selectbox("Показатель",list(METRICS),format_func=METRICS.get,label_visibility="collapsed")
    mode=left.segmented_control("Выборка",["HEL20","HEL5 · повторы","HEL5 · абляции"],default="HEL20",label_visibility="collapsed")
    mode=mode or "HEL20"
    main=mode=="HEL20"
    path=ROOT/"docs"/("hel20_analysis" if main else "hel5_analysis")
    if main:
        st.caption("20 сценариев  ·  4 архитектуры  ·  80 запусков · сравнение внутри сценария")
        data=pd.read_csv(path/"cases.csv")
        stats=data.groupby("a",sort=False)[list(METRICS)].mean().reindex(list(CODES)[:4]).reset_index()
        effects=pd.read_csv(path/"paired_effects.csv")
        st.caption("Успех — хотя бы одно подходящее путешествие в первых десяти. Ориентир паспорта — 16 из 20.")
    else:
        st.caption("5 сценариев  ·  по 3 наблюдения на условие  ·  70 дополнительных запусков")
        st.caption("Для четырёх исходных архитектур первый повтор взят из HEL20. Две абляции Blackboard сохраняют программную проверку.")
        first=2 if st.checkbox("Только повторы 2 и 3",False) else 1
        codes=list("WSMB" if mode.endswith("повторы") else "BQV")
        data=pd.read_csv(path/"summary.csv")
        stats=data[(data["first"]==first)&data.a.isin(codes)].copy()
        effects=pd.read_csv(path/"effects.csv")
        effects=effects[(effects["first"]==first)&effects.a.isin(codes)&effects.b.isin(codes)].copy()
        effects["comparison"]=effects.a.map(CODES)+" − "+effects.b.map(CODES)
        effects=effects.rename(columns={"measure":"metric","delta":"mean_delta","lo":"low","hi":"high","sign_p":"p"})
    stats["Архитектура"]=stats.a.map(CODES)

    pct=key in ("success","feasible")
    fmt=".0%" if pct else (".5f" if key=="cost_usd" else ".2f")
    if main:
        effects["comparison"]=effects.comparison.map(lambda v:" − ".join(CODES.get(c,c) for c in v.split("-")))
    table=effects[effects.metric==key]
    comparison(stats,table,key,METRICS[key],fmt)
    matrix(stats,data,main)
    if not main:st.caption("Знаки приведены в порядке повторов. Q в таблице — практическое качество.")
    st.subheader("Сравнение архитектур")
    st.dataframe(stats.set_index("Архитектура")[list(METRICS)].rename(columns=METRICS).round(5),width="stretch")
    st.subheader("Парные тесты")
    cols=["comparison","n","mean_delta","low","high","p"]+(["holm"] if main else [])
    if table.empty:st.caption("В архиве для этого показателя нет парного теста.")
    else:
        st.dataframe(table[cols].rename(columns=dict(comparison="Сравнение",mean_delta="Разница",low="ДИ ниж.",high="ДИ верх.",holm="p Holm")).round(4),hide_index=True,width="stretch")
        st.caption("Разница первого условия и второго. Для долей 0,10 означает 10 п.п. Единица анализа — сценарий. " +
                   ("Парные оценки с коррекцией Холма. Превосходство по одному наблюдаемому среднему не доказано." if main else
                    "Повторы усреднены внутри сценария. Пять сценариев дают низкую мощность знакового теста."))
    st.download_button("Скачать таблицу",data.to_csv(index=False).encode("utf-8-sig"),file_name=path.name+".csv")
    st.download_button("Скачать исследовательский отчёт",(path/"report.md").read_bytes(),file_name=path.name+".md")
