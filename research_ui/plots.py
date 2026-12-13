from design import COLORS,icon
from engine import CODES
import streamlit as st
import pandas as pd

def comparison(stats,table,key,title,fmt):
    names=dict(CODES,Q="Без вопросов",V="Без верификатора")
    def label(code):
        return f'<span style="color:{COLORS[code]}">{names[code]}</span>'
    cap=1 if key in ("success","feasible","Q","U") else max(stats[key].max(),.00001)
    bars=""
    for _,r in stats.iterrows():
        if pd.isna(r[key]):continue
        bars+=f'<div class="bar"><div>{label(r.a)}<b>{r[key]:{fmt}}</b></div><div class="track"><i style="width:{r[key]/cap*100}%;background:{COLORS[r.a]}"></i></div></div>'
    intervals=""
    if table.empty:intervals="<small>Для этого показателя в архиве нет парного теста.</small>"
    else:
        bound=max(.00001,table[["low","high","mean_delta"]].abs().max().max())*1.1
        for _,r in table.iterrows():
            a,b=r.comparison.split(" − ")
            codes={v:k for k,v in CODES.items()}
            x=lambda v:50+50*v/bound
            intervals+=f'<div class="pair"><div>{label(codes[a])} − {label(codes[b])}</div><div class="axis"><i style="left:{x(r.low)}%;width:{x(r.high)-x(r.low)}%"></i><b style="left:{x(r.mean_delta)}%"></b></div><span>{r.mean_delta:+.3g} &nbsp; [{r.low:.3g}, {r.high:.3g}]</span></div>'
    st.html(f"""<div class="charts"><section><h3>{icon('chart-column')}{title}</h3>{bars}</section>
    <section><h3>{icon('git-branch')}Парные различия <small>Δ и 95% ДИ · линия нуля по центру</small></h3>{intervals}</section></div>""")

def matrix(stats,data,main):
    if main:
        tab=data.pivot(index="a",columns="i",values="success").reindex(stats.a)
    else:
        tab=stats.set_index("a")[[s for s in stats if s.startswith("HEL")]]
    out="<div class='heat'><div></div>"+''.join(f'<small>{v}</small>' for v in tab.columns)
    for code,r in tab.iterrows():
        color=COLORS[code]
        out+=f'<b style="color:{color}">{CODES[code]}</b>'
        for v in r:
            chars=('+' if v else '-') if main else str(v)
            out+='<div>'+''.join(f'<span style="background:{color if c=="+" else "#fff0ce" if c=="0" else "#f0f2f6"};color:{"white" if c=="+" else "#657085"}">{c}</span>' for c in chars)+'</div>'
    legend="+ успех · − нет успеха" if main else "+ успех · 0 выполнимо без успеха · − нет выполнимого плана"
    st.html(f'<div style="overflow:auto"><h3>Успех по сценариям <small>{legend}</small></h3>'+out.replace("class='heat'",f"class='heat' style='grid-template-columns: minmax(200px,1fr) repeat({len(tab.columns)},minmax(28px,1fr))'")+"</div></div>")
