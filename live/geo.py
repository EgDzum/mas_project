"""Match OSM features by city, name and address. Never pick an ambiguous location."""

import json
import re
import unicodedata

from .common import utc


def norm(s):
    return "".join(x for x in unicodedata.normalize("NFD", s.casefold()) if x.isalnum())


def label_key(value):
    return norm(value.replace("&"," and "))


def venue_names(name, city):
    result={label_key(name)}
    for term in (city, city_key(city)):
        if term:
            result.add(label_key(re.sub(r"[, ]+("+re.escape(term)+r")$", "", name, flags=re.I)))
    return result-{""}


def city_key(value):
    key=norm(value)
    return {"vienna":"wien","prague":"praha","brussels":"bruxelles","brussel":"bruxelles","helsingfors":"helsinki"}.get(key,key)


def matches_address(value,tags):
    street=tags.get("addr:street","")
    number=tags.get("addr:housenumber","")
    if not street or not number:return False
    value=re.sub(r"^(\d+[A-Za-z]?),\s+",r"\1 ",value)
    parts=value.split(",")
    if len(parts)>1:
        suffix=parts[-1].strip()
        postal=tags.get("addr:postcode","")
        if postal and suffix.startswith(postal+" "):suffix=suffix[len(postal):].strip()
        if city_key(suffix)==city_key(tags["addr:city"]):value=",".join(parts[:-1])
    def form(text):
        text=re.sub(r"(?<=\d)\s+(?=[a-zA-Z]$)", "", text)
        return re.sub(r"(?<=\d)\s*([-\/])\s*(?=\d)",r"\1"," ".join(unicodedata.normalize("NFC",text).casefold().split()))
    for street_key,label in tags.items():
        if street_key!="addr:street" and not street_key.startswith("addr:street:"):continue
        for num in (number,tags.get("addr:streetnumber","")):
            if num and form(value) in (form(label+" "+num),form(num+" "+label)):
                return True
    return False


class MissingAccess(ValueError):
    def __init__(self,key,way,candidates):
        self.way=way
        self.candidates=candidates
        super().__init__(f"Missing or ambiguous public entrance for {key}, OSM way {way}, candidates {candidates}")


def hotel_name(name, city):
    variant=re.sub(r"[, ]+("+re.escape(city)+"|"+re.escape(city_key(city))+")$", "", name, flags=re.I)
    variant=re.sub(r"^(?:hotel|hotelli|hôtel)\s+|\s+(?:hotel|hotelli|hôtel)$","",variant, flags=re.I)
    return norm(variant)


def geocode(points, files):
    matches = {key: {} for key in points}
    doors = {}
    for file in files:
        with file.open(encoding="utf8") as src:
            for line in src:
                if '"entrance":' not in line and '"addr:city":' not in line:
                    continue
                typ, ident, tags, xy, refs = json.loads(line)
                if (
                    typ == "node"
                    and tags.get("entrance") in ("main", "yes")
                    and tags.get("access") in (None, "yes", "permissive", "customers", "public") and tags.get("foot") not in ("private","no")
                ):
                    doors[ident] = (tags["entrance"], xy)
                if "name" not in tags or "addr:city" not in tags:
                    continue
                names = {
                    label_key(tags[k])
                    for k in tags
                    if k in ("name", "official_name") or k.startswith("name:")
                }
                address = (
                    tags.get("addr:street", "") + " " + tags.get("addr:housenumber", "")
                )
                for key, p in points.items():
                    if city_key(p["city"]) != city_key(tags["addr:city"]):
                        continue
                    if not venue_names(p["name"],p["city"]).intersection(names) and not (
                        p["kind"]=="stay" and p.get("address") and tags.get("tourism")=="hotel"
                        and len(hotel_name(p["name"],p["city"]))>=5
                        and hotel_name(p["name"],p["city"])==hotel_name(tags["name"],p["city"])
                    ):
                        continue
                    if p["kind"] == "station":
                        if (
                            not (
                                tags.get("railway") == "station"
                                or tags.get("amenity") == "bus_station"
                                or tags.get("public_transport") == "station"
                            )
                            or not address.strip()
                        ):
                            continue
                        if p.get("address") and norm(address) != norm(p["address"]):
                            continue
                    elif not p["address"]:
                        category={"food":("amenity",{"restaurant","cafe","fast_food","food_court","pub","bar"}),
                                  "stay":("tourism",{"hotel","hostel","guest_house","apartment","motel"}),
                                  "place":("tourism",{"museum","attraction","gallery","zoo","aquarium"})}
                        field,allowed=category.get(p["kind"],("",set()))
                        if tags.get(field) not in allowed or label_key(p["name"]) not in names:
                            continue
                    elif not matches_address(p["address"],tags):
                        continue
                    matches[key][typ, ident] = (xy, refs, address)
    result = []
    for key, p in points.items():
        found = matches[key]
        if len(found) != 1:
            raise ValueError(f"{key}: expected one OSM match, got {list(found)}")
        (((typ, ident), (xy, refs, address)),) = found.items()
        if p["kind"]!="station" and not p.get("address") and not re.search(r"[^0-9 ]+.* [0-9]",address):
            raise ValueError("Missing complete OSM street and number")
        if typ != "node":
            entrances = sorted({i for i in refs if i in doors})
            main = [i for i in entrances if doors[i][0] == "main"]
            if len(main or entrances) == 1:
                ident = (main or entrances)[0]
                typ = "node"
                xy = doors[ident][1]
            else:
                raise MissingAccess(key,ident,sorted(set(main or entrances)))
        result.append(
            dict(
                p,
                id=key,
                address=p.get("address") or address,
                latitude=xy[0],
                longitude=xy[1],
                source_url=f"https://www.openstreetmap.org/{typ}/{ident}",
                checked_at=utc(),
            )
        )
    return result

def official_node(settings,key,ident,url,text):
    """Optional second index for named POIs missing an OSM address."""
    from urllib.parse import urlsplit
    from pathlib import Path
    from .common import load
    import hashlib,sys
    if not key.get("address") or norm(key["city"]) not in norm(text):
        return None
    if key["kind"] not in ("stay","food","place"):return None
    manifest=Path(settings["manifest"])
    raw=manifest.with_suffix(".osm.pbf")
    if not raw.is_file():return None
    with raw.open("rb") as stream:
        if hashlib.file_digest(stream,"sha256").hexdigest()!=load(manifest)["osm"]["sha256"]:
            raise ValueError("Wrong regional OSM source")
    def host(url):
        return (urlsplit(url).hostname or "").lower().removeprefix("www.")
    try:
        import osmium
    except ImportError:
        deps=str(Path(__file__).parent/".local"/"graphdeps")
        sys.path.insert(0,deps)
        try:
            import osmium
        except ImportError:return None
        finally:sys.path.remove(deps)
    options={"stay":("tourism",["hotel","hostel","guest_house"]),"food":("amenity",["cafe","restaurant","bar"]),"place":("tourism",["gallery","museum","attraction"])}
    tag,values=options[key["kind"]]
    hits=[]
    for r in osmium.FileProcessor(str(raw)).with_filter(osmium.filter.TagFilter(*[(tag,v) for v in values])):
        website=r.tags.get("website") or r.tags.get("contact:website")
        if not website or not host(url) or host(website)!=host(url):continue
        if not r.is_node() or not r.location.valid():continue
        if r.tags.get("addr:city") and city_key(r.tags["addr:city"])!=city_key(key["city"]):continue
        if r.tags.get("addr:housenumber") and r.tags.get("addr:street") and not matches_address(key["address"],dict(r.tags)):continue
        phone=re.sub(r"\D","",r.tags.get("contact:phone") or r.tags.get("phone") or "")
        if len(phone)<9 or not re.search(r"(?<!\d)0?"+r"[ .()-]*".join(phone[-9:])+r"(?!\d)",text):continue
        compare=hotel_name if key["kind"]=="stay" else lambda name,town:label_key(name)
        if not r.tags.get("name") or compare(r.tags["name"],key["city"])!=compare(key["name"],key["city"]):continue
        hits.append(dict(key,id=ident,latitude=r.location.lat,longitude=r.location.lon,source_url=f"https://www.openstreetmap.org/node/{r.id}",checked_at=utc()))
    return hits[0] if len(hits)==1 else None
