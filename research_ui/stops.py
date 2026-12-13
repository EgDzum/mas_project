from datetime import datetime
import streamlit as st
from html import escape

MEALS={"breakfast":"Завтрак","lunch":"Обед","dinner":"Ужин","snack":"Перекус"}
TYPES={"visit":"Достопримечательность","check_in":"Заселение","check_out":"Выселение",
       "rest":"Отдых","buffer":"Запас времени","luggage":"Багаж","transport":"Междугородний транспорт",
       "transfer":"Переезд"}

def category(event):
    if event["type"]=="meal":
        return "Питание · "+MEALS.get(event.get("meal_type"),"Приём пищи")
    return TYPES.get(event["type"],event["label"])

def hours(item,date):
    for h in item.get("opening_hours") or []:
        if h["date"]!=date:continue
        if h["status"]=="closed":return "Закрыто"
        if h["status"]=="open":
            return ", ".join(i["start_at"][11:16]+"–"+i["end_at"][11:16] for i in h["intervals"])
    return "Расписание не подтверждено"

def timing(event):
    a,b=map(datetime.fromisoformat,(event["start_at"],event["end_at"]))
    return f"{a:%H:%M} – {b:%H:%M}"+(" (+1 день)" if a.date()!=b.date() else "")

