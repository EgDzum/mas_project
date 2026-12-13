"""Shared tokens, local Lucide icons and the navigation shell."""
import base64,json
from functools import lru_cache
from html import escape
import streamlit as st
from engine import HERE,read

ASSETS=HERE/"assets"
ICONS=read(ASSETS/"icons.json")
COLORS=dict(W="#46617e", S="#00877b", M="#9957ca", B="#2454eb", Q="#bf651a", V="#ae4569")
def b64(data):
    return base64.b64encode(data).decode()

def icon(name):
    return f'<img class="glyph" alt="" src="data:image/svg+xml;base64,{b64(ICONS[name].encode())}">'

def safejson(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(",",":"),allow_nan=False).replace("<",r"\u003c").replace(">",r"\u003e").replace("&",r"\u0026")

@lru_cache
def basecss():
    text=""
    for name in ("latin-ext","cyrillic","latin"):
        text+="@font-face{font-family:Inter; font-weight:100 900;src:url(data:font/woff2;base64,"+b64((ASSETS/(name+".woff2")).read_bytes())+") format('woff2')}"
    return text+(HERE/"base.css").read_text("utf8")

def frame(body,title,kind="trip"):
    with st.container(key=kind+"frame"):
        st.iframe("<!doctype html><html lang='ru'><meta charset='utf-8'><style>"+basecss()+"</style>"+body+"</html>",height=570,alt=title)

def stats(values):
    st.html('<div class="measures">'+''.join(f'<div>{icon(i)}<span>{escape(k)}</span><b>{escape(str(v))}</b></div>' for i,k,v in values)+'</div>')

def go(name):
    st.session_state.section=name

def navigation():
    current=st.session_state.setdefault("section","Travel Planner")
    style=(HERE/"shell.css").read_text("utf8")
    keys={"plan":"map","inspect":"network","research":"chart-column","replan":"square-pen",
          "verify":"shield-check","brief":"file-text"}
    for k,i in keys.items():
        style+=f'.st-key-{k} button::before{{content:"";width:17px;height:17px;flex-shrink:0;background:currentColor;mask:url(data:image/svg+xml;base64,{b64(ICONS[i].encode())}) center/contain no-repeat}}'
    st.html("<style>"+basecss()+style+"</style>")
    with st.container(key="nav"):
        cols=st.columns([1.52,1,1,1.31,1.28],vertical_alignment="center",gap="small")
        cols[0].html(f'<div class="brand">{icon("map-pinned")} Helsinki <span>Studio</span></div>')
        for col,key,name in zip(cols[1:4],keys,("Travel Planner","Agent Inspector","Research Dashboard")):
            col.button(name,key=key,type="primary" if name==current else "secondary",
                on_click=go,args=(name,),width="stretch")
        cols[-1].html('<div class="offline">'+icon("database")+'Offline Research</div>')
    return current
