"""Read local captures and display earlier proposals without contacting a model."""

import re
import sys

from .common import HOME, load
from .draft import documents, show, verified


def main(key):
    if not re.fullmatch("[a-f0-9]{16}", key):
        raise ValueError("Expected live session ID")
    d = HOME / key
    docs = documents(d)
    print("Страниц с проверенной контрольной суммой", len(docs))
    for file in sorted(
        d.glob("dialog-*.json"), key=lambda p: int(p.stem.split("-")[1])
    ):
        entry = load(file)
        items = entry.get("catalog") or load(d / "catalog.json")
        for item in items.values():
            page = verified(d, item["proof"])
            if item["source"]["source_url"] != page["url"]:
                raise ValueError("Changed source")
            for n, text in item["source"]["original_fields"].items():
                if text != re.sub(r" \[ref=\w+\]", "", page["lines"][int(n) - 1]):
                    raise ValueError("Changed citation")
        print(file.name)
        show(entry["result"], items)


if __name__ == "__main__":
    main(sys.argv[1])
