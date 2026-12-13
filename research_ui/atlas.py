"""Offline map geometry from Valhalla polyline6 shapes."""
from src.routing.store import RouteStore

def decode(shape):
    a=b=value=shift=0
    pair=[]
    for char in shape:
        n=ord(char)-63
        value|=(n&31)<<shift
        if n>=32:
            shift+=5
            continue
        pair.append(~(value>>1) if value&1 else value>>1)
        value=shift=0
        if len(pair)==2:
            a+=pair[0]
            b+=pair[1]
            yield a/1e6,b/1e6
            pair=[]

def geometry(folder,items,locations):
    store=RouteStore(folder/"routes.sqlite",read_only=True)
    markers={}
    legs={}
    for e in items:
        if e["type"]!="transfer":continue
        route=store.get(e["reference_id"])
        if not route:continue
        legs[e["id"]]=route
        for key,p in [(route.origin_id,route.origin_coordinates),(route.destination_id,route.destination_coordinates)]:
            markers.setdefault(key,(p.latitude,p.longitude))
    return markers,legs
