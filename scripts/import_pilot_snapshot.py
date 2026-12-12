"""Import or verify the local pilot snapshot without network or LLM calls."""

import argparse
import json
from pathlib import Path
import tomllib

from _bootstrap import ROOT
from src.pilot_import import import_snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/helsinki.toml")
    parser.add_argument("--output", type=Path, help="Use a new snapshot directory for a separate import")
    parser.add_argument("--check", action="store_true", help="Compare a fresh in-memory import with saved files")
    args = parser.parse_args()
    try:
        path = args.config.resolve()
        with path.open("rb") as stream:
            config = tomllib.load(stream)
        manifest = import_snapshot(path.parent / config["source_dir"],
                                   args.output or path.parent / config["snapshot_dir"], config, check=args.check)
    except (ImportError, ValueError, OSError, KeyError) as exc:
        parser.exit(2, f"Import failed: {exc}\n")
    print(json.dumps({k: manifest[k] for k in ("dataset_id", "schema_version", "record_counts", "total_records", "resolved_location_links")},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
