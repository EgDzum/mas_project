"""Lossless per-request projection. References never cross a request boundary."""
from copy import deepcopy
from itertools import groupby

from ..contracts import digest

# Same provenance fields as Team.sources. Changes to the source contract fall
# back to transmitting the full record until the projection is updated.
SOURCE_FIELDS = ("name", "price", "source_url", "evidence_seq", "checked_at", "location_id", "from_id", "to_id")


def offer_tables(offers):
    tables = []
    for columns, keys in groupby(offers, key=lambda ref: tuple(offers[ref])):
        keys = list(keys)
        shared = {}
        if len(keys) >= 3:
            first = offers[keys[0]]
            shared = {k: first[k] for k in columns
                      if all(digest(offers[key][k]) == digest(first[k]) for key in keys[1:])}
        fields = [k for k in columns if k not in shared]
        tables.append(dict(columns=fields, shared=shared,
                           rows={key: [offers[key][k] for k in fields] for key in keys}))
    return tables


def board_view(context):
    """Factor repeated columns, source snapshots, versions and previous summaries."""
    data = deepcopy(context)
    if data["board"]:
        data["board_format"] = ("Read rows in columns order plus shared fields. offer_in points to the source card by offer ID "
                                "in that post. same_version_in and summary_from reuse the exact earlier "
                                "version and summary. All references are local to this board.")
    cards, versions, summaries = {}, {}, {}
    for post in data["board"]:
        key = post["handoff_id"]
        summaries.setdefault(post["summary"], key)
        if post.get("offers"):
            cards[key] = post.pop("offers")
            post["offer_tables"] = offer_tables(cards[key])
        for version, record in post.get("versions", {}).items():
            identity = (version, digest(record))
            if identity in versions:
                post["versions"][version] = {"same_version_in": versions[identity]}
                continue
            versions[identity] = key
            for ref, source in record.get("sources", {}).items():
                origin = source.get("handoff_id")
                card = cards.get(origin, {}).get(ref)
                if card and digest(source) == digest(source_from_card(origin, card)):
                    record["sources"][ref] = {"offer_in": origin}
            stops = record.get("intent", {}).get("stops")
            if stops and all(tuple(s) == tuple(stops[0]) for s in stops):
                record["intent"]["stops"] = dict(columns=list(stops[0]), rows=[list(s.values()) for s in stops])
    for prior in data.get("previous", []):
        if prior.get("summary") in summaries:
            prior["summary_from"] = summaries[prior.pop("summary")]
    return data


def source_from_card(origin, card):
    return dict(handoff_id=origin, **{k: card[k] for k in SOURCE_FIELDS if k in card})


def restore_view(context):
    """Audit inverse on JSON, including changed revisions of the same version."""
    data = deepcopy(context)
    data.pop("board_format", None)
    posts = {}
    for post in data["board"]:
        if "offer_tables" in post:
            post["offers"] = {ref: {**table.get("shared", {}), **dict(zip(table["columns"], values, strict=True))}
                              for table in post.pop("offer_tables") for ref, values in table["rows"].items()}
        for version, record in post.get("versions", {}).items():
            if "same_version_in" in record:
                post["versions"][version] = deepcopy(posts[record["same_version_in"]]["versions"][version])
                continue
            for ref, source in record.get("sources", {}).items():
                if "offer_in" in source:
                    origin = source["offer_in"]
                    record["sources"][ref] = source_from_card(origin, posts[origin]["offers"][ref])
            stops = record.get("intent", {}).get("stops")
            if isinstance(stops, dict):
                record["intent"]["stops"] = [dict(zip(stops["columns"], row, strict=True)) for row in stops["rows"]]
        posts[post["handoff_id"]] = post
    for prior in data.get("previous", []):
        if "summary_from" in prior:
            prior["summary"] = posts[prior.pop("summary_from")]["summary"]
    return data
