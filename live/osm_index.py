"""Build the small address/entrance index for a local live Valhalla region."""

import argparse
import hashlib
import json
from pathlib import Path
from .common import load


def build(manifest, source, target):
    # Optional dependency for index preparation only.
    import osmium

    with source.open("rb") as f:
        if (
            hashlib.file_digest(f, "sha256").hexdigest()
            != load(manifest)["osm"]["sha256"]
        ):
            raise ValueError("PBF differs from regional routing manifest")
    if target.exists():
        raise FileExistsError(target)
    tmp = target.with_suffix(target.suffix + ".partial")
    with tmp.open("x", encoding="utf-8") as out:

        class Features(osmium.SimpleHandler):
            def node(self, node):
                if (
                    "entrance" in node.tags
                    or "addr:city" in node.tags
                    and "name" in node.tags
                ) and node.location.valid():
                    out.write(
                        json.dumps(
                            [
                                "node",
                                node.id,
                                dict(node.tags),
                                [node.location.lat, node.location.lon],
                                [],
                            ],
                            ensure_ascii=False,
                        )
                        + "\n"
                    )

            def way(self, way):
                if "addr:city" in way.tags and "name" in way.tags:
                    out.write(
                        json.dumps(
                            [
                                "way",
                                way.id,
                                dict(way.tags),
                                None,
                                [node.ref for node in way.nodes],
                            ],
                            ensure_ascii=False,
                        )
                        + "\n"
                    )

        Features().apply_file(str(source))
    tmp.rename(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in ("manifest", "source", "target"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    build(args.manifest, args.source, args.target)
