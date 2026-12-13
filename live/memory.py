"""Private live observations only. Never reuse an itinerary or a rail quote."""
from datetime import datetime, timezone, timedelta
from pathlib import Path
import shutil
from .common import load, save
from .core.contracts import digest
from .draft import documents
from .geo import city_key,norm
from .revisions import promote

def recent(stamp,now):
    return timedelta(0)<=now-datetime.fromisoformat(stamp)<timedelta(days=1)

def recall(job,state,archives=None):
    """Reuse only recent web evidence. Re-run the normalizer and /locate."""
    pilot=state["manifest"]["pilot"]
    now=datetime.now(timezone.utc)
    seen=set()
    log=[]
    if archives is None:
        archives=[job.parent,Path(__file__).parent/".local"/"trial"]
    for root in archives:
        for pointer in sorted(root.glob("*/current.json"),reverse=True):
            if pointer.parent.resolve()==job.resolve():continue
            head=load(pointer)
            source=load(pointer.parent/("catalog-%d.json"%head["revision"]))
            if source.pop("seal")!=head["seal"] or digest(source)!=head["seal"]:continue
            old=source["manifest"]["pilot"]
            if not old.get("conditional") or city_key(old["destination"])!=city_key(pilot["destination"]) or old["timezone"]!=pilot["timezone"]:continue
            for obs in source["observations"]:
                k=obs["kind"]
                if k not in ("places","food","stays"):continue
                key=obs["session"]
                if len(key)!=16 or any(c not in "0123456789abcdef" for c in key):continue
                rows=[r for r in source["catalogs"][k]["items"] if r["id"] in obs["ids"] and recent(r["checked_at"],now)]
                if not rows or (key,k) in seen:continue
                src=root/key
                try:
                    docs=documents(src)
                    if digest(docs)!=obs["documents"]:raise ValueError("Changed source")
                    target=job.parent/key
                    if not target.exists():
                        shutil.copytree(src,target,ignore=shutil.ignore_patterns("*.sqlite*","events.jsonl"))
                    if digest(documents(target))!=obs["documents"]:raise ValueError("Cache collision")
                    seen.add((key,k))
                    candidates=[]
                    for label in ("cards","extraction","retry"):
                        file=target/(label+".json")
                        if not file.exists():continue
                        data=load(file)
                        for x in data if label=="cards" else data["offers"]:
                            if type(x["document"])!=int or not 0<=x["document"]<len(docs):continue
                            proof=docs[x["document"]]["proof"]
                            if not recent(proof["checked_at"],now):continue
                            if not any(r["name"]==x["name"] and r["source_url"]==proof["source_url"] and
                                (k!="stays" or r["room_type"]==x["room_type"]) for r in rows):continue
                            if k!="stays":
                                hours=[h for h in x.get("hours",[]) if pilot["departure_date"]<=h["date"]<=pilot["return_date"]]
                                if not hours:
                                    from .offers import weekly_rows
                                    hours=weekly_rows(docs[x["document"]]["lines"],pilot["departure_date"],pilot["return_date"])
                                if not hours:continue
                                x=dict(x,hours=hours)
                            # Keep a rate only for the same scope as an explicitly tagged estimate.
                            if k=="stays" or any(old.get(f)!=pilot.get(f) for f in ("currency","adults","departure_date","return_date")):
                                x=dict(x,price="",price_quote="")
                            if any(norm(item["name"])==norm(x["name"]) and
                                   norm(item.get("address") or "")==norm(x.get("address") or "") and
                                   (k!="stays" or item["room_type"]==x["room_type"])
                                   and item["checked_at"]>=proof["checked_at"] for item in state["catalogs"][k]["items"]):continue
                            if x not in candidates:candidates.append(x)
                    if not candidates:continue
                    state,result=promote(job,state,target,k,candidates)
                    log.append(dict(session=key,kind=k,**result))
                except (ValueError,KeyError,OSError,TypeError) as exc:
                    log.append(dict(session=key,error=str(exc)[:160]))
    save(job/"recall.json",log)
    return state
