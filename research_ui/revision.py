"""Translate a selected itinerary and explicit edits into a new public request."""
from copy import deepcopy
from src.schemas import parse_scenario

def revise(request, plan, *, notes, budget, pace, walking, required, replace, answers):
    result=deepcopy(request)
    result.pop("budget_kopecks",None)
    result.update(id="personal",budget_minor=round(budget*100))
    result["preferences"]["pace"]=pace
    result["constraints"].update(max_walking_minutes_per_day=walking,required_place_ids=required)
    lines=[]
    for e in plan["items"]:
        if e["type"] in ("transfer","buffer"):continue
        marker=" — предложить замену" if e["id"] in replace else ""
        lines.append(f'{e["start_at"][8:16].replace("T"," ")}–{e["end_at"][11:16]} {e["type"]} {e["label"]} ({e.get("reference_id") or ""}){marker}')
    result["notes"]=(
        "Перепланируй выбранное путешествие. Обязательные условия заданы полями запроса. "
        "По возможности сохрани остальные решения. Проверь заново расписание, переезды и цены.\n"
        +notes.strip()+"\n"
        +("Ответы предыдущей пользовательской сессии, если не противоречат новым условиям: "+str(answers)+"\n" if answers else "")
        +"Исходный маршрут по дням декабря (ориентир, не подтверждение):\n"+"\n".join(lines))
    parse_scenario(result)
    return result
