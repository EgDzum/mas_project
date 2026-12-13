from design import ICONS
from datetime import datetime
from html import escape as esc
from functools import lru_cache
from urllib.parse import urlsplit
from design import frame,ASSETS,b64,safejson
icon=ICONS.__getitem__
from engine import HERE
from atlas import geometry,decode
from stops import category,timing,hours

def money(n):
    return "—" if n is None else f"{n/100:.2f} €"

def project(a,b):
    return [round((b-24.94)*55400),round((60.17-a)*111320)]

@lru_cache
def base():
    return b64((ASSETS/"osm.json.gz").read_bytes())

def detail(item,event):
    info=[]
    def add(key,value):
        if value is not None and value!="":
            info.append(f'<div><b>{esc(key)}</b>{esc(str(value))}</div>')
    add("Адрес",item.get("address"))
    if event["type"] in ("meal","visit"):
        add("Часы работы",hours(item,event["start_at"][:10]))
        if item.get("recommended_duration_minutes"):
            add("Рекомендация",str(item["recommended_duration_minutes"])+" мин")
    add("Категория",item.get("category"))
    add("Описание",item.get("notes"))
    add("Оценка цены",item.get("price_basis"))
    if event["type"] in ("check_in","check_out"):
        add("Номер",item.get("room_type"))
        add("Заселение с",item.get("check_in_from"))
        add("Выезд до",item.get("check_out_until"))
    for field,title in [("reservation_required","Бронь столика"),("booking_required","Бронирование"),("ticket_required","Билет"),("breakfast_included","Завтрак включён")]:
        if field in item:add(title,{True:"да",False:"нет"}.get(item[field],"нет данных"))
    if item.get("checked_at"):add("Проверено",item["checked_at"][:10])
    source=item.get("source_url") or ""
    if urlsplit(source).scheme in ("http","https"):
        info.append(f'<a href="{esc(source)}" rel="noopener noreferrer" target="_blank">Источник {icon("arrow-up-right")}</a>')
    return "".join(info)

def trip(folder,plan,places,locations,lines):
    charges={l["label"]:l for l in lines}
    days=[]
    all_routes={}
    for day in (1,2):
        events=[e for e in plan["items"] if e["day"]==day]
        markers,legs=geometry(folder,events,locations)
        all_routes.update(legs)
        points=[dict(p=project(*coord),name=locations.get(key,{}).get("name",key)) for key,coord in markers.items()]
        paths=[]
        rows=[]
        current=-1
        for e in events:
            kind=e["type"]
            rid=e.get("reference_id")
            item=places.get(rid,{})
            r=legs.get(e["id"])
            if r:
                current=list(markers).index(r.destination_id)
                mode={"pedestrian":"Пешком","multimodal":"Общественный транспорт","auto":"Автомобиль"}.get(r.actual_mode,r.actual_mode)
                for shape in r.geometry or ():
                    if shape:paths.append([r.actual_mode,[project(*p) for p in decode(shape)]])
                rows.append(f'<div class="leg">{icon("footprints" if r.actual_mode=="pedestrian" else "tram-front")} {esc(mode)} · {r.distance_m/1000:.2f} км · {r.duration_seconds/60:.0f} мин</div>')
                continue
            title=item.get("name") or e["label"]
            label=category(e)
            glyph={"visit":"landmark","meal":"utensils","check_in":"bed-double","check_out":"bed-double","rest":"moon","luggage":"luggage"}.get(kind,"clock-3")
            if kind=="transport":
                train=item.get("mode")=="train"
                glyph="train-front" if train else "bus"
                label=("Поезд" if train else "Автобус")+" · "+e["label"]
                title=" → ".join((item.get(k) or {}).get("name","") for k in ("from_station","to_station"))
                if item.get("direction")=="outbound" and points:current=0
            elif kind in ("rest","buffer","luggage"):
                title=label
                label=item.get("name") or ""
            line=charges.get("stay" if kind=="check_in" else e["id"])
            price=money(line["cost_minor"]) if line else ""
            if price and item.get("price",{}).get("price_kind")=="estimated":price="≈ "+price
            rows.append(f'<details data-point="{current}"><summary><time>{esc(timing(e))}</time><i>{ICONS[glyph]}</i><section><small>{esc(label)}</small><b>{esc(title)}</b></section><strong>{price}</strong>{icon("chevron-down")}</summary><article>{detail(item,e) or esc(e["label"])}</article></details>')
        days.append(dict(points=points,paths=paths,rows="".join(rows),distance=round(sum(r.walking_distance_m for r in legs.values())/1000,2)))
    source=(HERE/"trip.html").read_text("utf8")
    for marker,glyph in [("PLUS","plus"),("MINUS","minus"),("RESET","focus"),("WALK","footprints")]:
        source=source.replace("@"+marker,ICONS[glyph])
    frame(source.replace("@OSM",base()).replace("@DAYS",safejson(days)),"Программа и карта Хельсинки")
    return all_routes
