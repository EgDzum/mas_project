"""Local JSON <-> XLSX catalog editor. No API or benchmark generation."""
import argparse
import json
from pathlib import Path
from zipfile import BadZipFile
from xml.etree.ElementTree import ParseError
from _bootstrap import ROOT
from src.offline import deny_network


def main():
    deny_network()
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("to-excel", "to-json", "check"):
        p = sub.add_parser(command)
        p.add_argument("--input", type=Path, required=True)
        if command != "check":
            p.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        from src.catalog_excel import export_workbook, import_to_json, import_workbook, WorkbookError
        from openpyxl.utils.exceptions import InvalidFileException
    except ImportError:
        print(json.dumps({"ok": False, "error": r"Установите зависимость: .\.venv\Scripts\python.exe -m pip install -r requirements-editor.txt"}, ensure_ascii=False))
        return 2
    try:
        if args.command == "to-excel":
            result = export_workbook(args.input, args.output)
        elif args.command == "to-json":
            result = import_to_json(args.input, args.output)
        else:
            _, _, result = import_workbook(args.input)
        print(json.dumps({"ok": True, "result": result}, ensure_ascii=False, indent=2))
        return 0
    except WorkbookError as exc:
        print(json.dumps({"ok": False, "issues": exc.issues}, ensure_ascii=False, indent=2))
        return 2
    except (ValueError, OSError, KeyError, TypeError, BadZipFile, InvalidFileException, ParseError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
