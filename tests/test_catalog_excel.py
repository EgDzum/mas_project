"""Local editor contract tests against real catalogs and isolated edited workbooks."""
from copy import deepcopy
from datetime import datetime, time
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from uuid import uuid4

try:
    from openpyxl import load_workbook
except ImportError:
    raise unittest.SkipTest("Optional editor dependency: install requirements-editor.txt")

from src.catalog_excel import (export_workbook, import_workbook, import_to_json, read_documents,
                               WorkbookError, ALL, SHEETS)
from src.catalog import load_catalogs
from src.offline import deny_network
from tests.test_validation import working_directory

ROOT = Path(__file__).resolve().parents[1]


class CatalogExcelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        deny_network()
        cls.root = ROOT / "tests/.tmp" / ("excel_"+uuid4().hex)
        cls.root.mkdir()
        cls.book = cls.root / "base.xlsx"
        cls.original = read_documents(ROOT/"data/snapshot")
        export_workbook(ROOT/"data/snapshot", cls.book)

    @classmethod
    def tearDownClass(cls):
        if cls.root.resolve().is_relative_to((ROOT/"tests/.tmp").resolve()):
            shutil.rmtree(cls.root)

    def mutate(self, folder, sheet, row, field, value):
        wb = load_workbook(self.book)
        wb[sheet].cell(row, list(ALL[sheet]).index(field)+1, value)
        if value is None:
            wb[sheet].cell(row, list(ALL[sheet]).index(field)+1).value = None
        path = Path(folder)/"changed.xlsx"
        wb.save(path)
        return path

    def assert_bad(self, sheet, row, field, value, expected_field=None):
        with working_directory() as folder:
            path = self.mutate(folder, sheet, row, field, value)
            with self.assertRaises(WorkbookError) as raised:
                import_workbook(path)
            issues = raised.exception.issues
            self.assertTrue(any(x["sheet"] == sheet and x["row"] == row and x["field"] == (expected_field or field)
                                and x["sheet_number"] > 0 and x["column"] for x in issues), issues)

    def test_all_five_catalogs_ids_nulls_nested_and_metadata_roundtrip(self):
        actual, editor, report = import_workbook(self.book)
        self.assertEqual(self.original, actual)
        self.assertEqual({"transport":20, "stays":50, "places":6, "food":5, "transfers":14}, report["counts"])
        for k in actual:
            self.assertEqual([r["id"] for r in self.original[k]["items"]], [r["id"] for r in actual[k]["items"]])
        self.assertEqual(50, sum(r["price"]["includes_mandatory_fees"] is None for r in actual["stays"]["items"]))
        self.assertTrue(all(r["latitude"] is None and r["longitude"] is None for r in editor["locations"]))
        self.assertTrue(report["catalogs_valid"])
        self.assertFalse(report["trip_feasibility_evaluated"])
        self.assertEqual(3, report["existing_validator"]["exit_code"])  # no invented scenario/plan
        self.assertEqual([], report["existing_validator"]["violations"])

    def test_excel_has_tables_filters_validation_comments_and_literal_strings(self):
        wb = load_workbook(self.book)
        for name in ("Transport", "Stays", "Places", "Food", "Locations", "Transfers", "Sources", "README"):
            self.assertIn(name, wb.sheetnames)
            self.assertEqual("A2", wb[name].freeze_panes)
            self.assertTrue(wb[name].auto_filter.ref)
        self.assertTrue(wb["Transport"].tables)
        self.assertTrue(wb["Transport"].data_validations.count)
        self.assertTrue(wb["Transport"].conditional_formatting)
        self.assertTrue(wb["Transport"]["A1"].comment)
        ws = wb["Sources"]
        self.assertTrue(ws.cell(2, list(ALL["Sources"]).index("source_url")+1).hyperlink)

    def test_optional_values_empty_structures_long_text_and_all_nested_tables(self):
        docs = deepcopy(self.original)
        t = docs["transport"]["items"][0]
        t["notes"] = "#LONG:literal "+"я"*35000
        t["price"]["amount_kopecks"] = 1234567890123456789
        t.update(verified_fields=["price", "timetable"], features={"comfort":100},
                 reviews=[{"source_url":"https://example.org/review", "checked_at":None,
                           "summary":"=literal, not a formula", "rating":1.2345678901234567, "scale":5}],
                 original_fields={"null":None,"empty":"","array":[None,True,False,{},[],[1,"x"]],
                                  "long":"z"*70000,"float":1.2345678901234567,"huge":10**80})
        docs["transport"]["items"][1]["notes"] = "#ABSENT"
        docs["transport"]["items"][2]["notes"] = "#TEXT:XML controls: \x00\x0b\uffff"+"я"*35000
        stay = docs["stays"]["items"][0]
        stay["luggage_price"] = None
        docs["stays"]["items"][1]["luggage_price"] = {"amount_kopecks":0,"currency":"RUB","price_unit":"group_storage",
                                                                 "price_kind":"free","includes_mandatory_fees":True,"group_size_adults":None}
        stay["breakfast_hours"] = [{"date":"2026-10-17","status":"unknown","intervals":None},
                                    {"date":"2026-10-18","status":"closed","intervals":[]}]
        place = docs["places"]["items"][0]
        place["booking_confirmations"] = [{"id":"slot1","start_at":"2026-10-17T11:00:00+03:00",
            "end_at":"2026-10-17T12:00:00+03:00","adults":2,"source_url":None,"checked_at":None},
            {"id":"slot2","start_at":"2026-10-18T11:00:00+03:00","end_at":"2026-10-18T12:00:00+03:00",
             "adults":2,"source_url":None,"checked_at":None,"assumption_id":None}]
        docs["food"]["items"][0]["meal_types"] = None
        docs["food"]["items"][1]["meal_types"] = []
        docs["transfers"]["items"][0]["departure_windows"] = None
        docs["transfers"]["items"][1]["departure_windows"] = []
        docs["transfers"]["items"][2]["departure_windows"] = [{"start_at":"2026-10-17T05:00:00+03:00","end_at":"2026-10-17T23:00:00+03:00"}]
        docs["transfers"]["items"][0]["walking_minutes"] = None
        with working_directory() as folder:
            source = Path(folder)/"json"
            source.mkdir()
            for kind, doc in docs.items():
                (source/(kind+".json")).write_text(json.dumps(doc,ensure_ascii=False),encoding="utf-8")
            book = Path(folder)/"nested.xlsx"
            export_workbook(source, book)
            actual, _, _ = import_workbook(book)
            self.assertEqual(docs, actual)
            wb = load_workbook(book)
            self.assertGreater(wb["LongText"].max_row, 2)
            self.assertTrue(all(c.data_type != "f" for ws in wb for row in ws for c in row))

    def test_new_row_is_exported_without_original_json_backup(self):
        with working_directory() as folder:
            wb = load_workbook(self.book)
            ws = wb["Food"]
            values = [c.value for c in ws[2]]
            values[0] = "food_new"
            values[list(ALL["Food"]).index("original_fields.state")] = "absent"
            ws.append(values)
            loc = wb["Locations"]
            loc.append(["food_new", "food", None, None, "unknown", None, None, None])
            book = Path(folder)/"new.xlsx"
            wb.save(book)
            actual, _, _ = import_workbook(book)
            self.assertEqual("food_new", actual["food"]["items"][-1]["id"])
            self.assertEqual([], actual["food"]["items"][-1]["opening_hours"])

    def test_coordinates_and_editor_status_survive_json_excel_json(self):
        with working_directory() as folder:
            wb = load_workbook(self.book)
            ws = wb["Locations"]
            for key, value in (("latitude",0),("longitude",43.97788712345678),("coordinate_status","estimated")):
                ws.cell(2,list(ALL["Locations"]).index(key)+1,value)
            wb["Transport"].cell(2,list(ALL["Transport"]).index("confirmation_status")+1,"needs_review")
            book = Path(folder)/"coordinates.xlsx"
            wb.save(book)
            target = Path(folder)/"new_snapshot"
            import_to_json(book,target)
            self.assertEqual(self.original,read_documents(target))
            second = Path(folder)/"second.xlsx"
            export_workbook(target,second)
            a,e,_ = import_workbook(second)
            self.assertEqual(0,e["locations"][0]["latitude"])
            self.assertEqual(43.97788712345678,e["locations"][0]["longitude"])
            self.assertEqual("needs_review",e["confirmation_statuses"]["transport"]["train_out_01"])
            self.assertEqual(self.original,a)
            self.assertEqual(5,len(load_catalogs(target)))

    def test_missing_required(self):
        self.assert_bad("Transport",2,"id",None)

    def test_duplicate_id(self):
        self.assert_bad("Transport",3,"id","train_out_01")

    def test_cross_catalog_duplicate_id(self):
        self.assert_bad("Food",2,"id","place_01")

    def test_bad_reference(self):
        self.assert_bad("Transfers",2,"from_id","missing_location")

    def test_bad_destination_reference_reports_destination_column(self):
        self.assert_bad("Transfers",2,"to_id","missing_location")

    def test_orphan_source_reference(self):
        self.assert_bad("Sources",2,"object_id","missing_object")

    def test_bad_enum(self):
        self.assert_bad("Transport",2,"direction","Москва")

    def test_invalid_price_unit(self):
        self.assert_bad("Transport",2,"price.price_unit","ticket")

    def test_known_but_inappropriate_price_unit(self):
        self.assert_bad("Transport",2,"price.price_unit","room_night")

    def test_state_cannot_silently_change_from_absent_marker_to_list(self):
        self.assert_bad("Food",2,"opening_hours.state","#ABSENT")

    def test_native_excel_dates_and_local_times(self):
        with working_directory() as folder:
            wb = load_workbook(self.book)
            ws = wb["Stays"]
            ws.cell(2,list(ALL["Stays"]).index("check_in_date")+1,datetime(2026,10,17))
            ws.cell(2,list(ALL["Stays"]).index("check_in_from")+1,time(15,30))
            path = Path(folder)/"dates.xlsx"
            wb.save(path)
            docs,_,_ = import_workbook(path)
            self.assertEqual("15:30",docs["stays"]["items"][0]["check_in_from"])
            self.assertEqual("2026-10-17",docs["stays"]["items"][0]["check_in_date"])

    def test_boolean_is_not_a_price(self):
        self.assert_bad("Transport",2,"price.amount_kopecks",True)

    def test_fractional_price(self):
        self.assert_bad("Transport",2,"price.amount_kopecks",100.5)

    def test_negative_price(self):
        self.assert_bad("Transport",2,"price.amount_kopecks",-1)

    def test_bad_date(self):
        self.assert_bad("Transport",2,"service_date","2026-02-30")

    def test_missing_timezone(self):
        self.assert_bad("Transport",2,"departure_at","2026-10-17T06:30:00")

    def test_arrival_before_departure(self):
        self.assert_bad("Transport",2,"arrival_at","2026-10-17T05:30:00+03:00")

    def test_date_inconsistent_with_timetable(self):
        self.assert_bad("Transport",2,"service_date","2026-10-18")

    def test_checkout_before_checkin(self):
        self.assert_bad("Stays",2,"check_out_date","2026-10-16")

    def test_invalid_coordinate(self):
        self.assert_bad("Locations",2,"latitude",91)

    def test_partial_coordinate(self):
        self.assert_bad("Locations",2,"latitude",56,expected_field="longitude")

    def test_coordinate_confirmation_requires_evidence(self):
        self.assert_bad("Locations",2,"coordinate_status","verified")

    def test_required_sidecar_status_cannot_be_omitted(self):
        self.assert_bad("Locations",2,"coordinate_status","#ABSENT")

    def test_location_duplicate(self):
        wb = load_workbook(self.book)
        self.assert_bad("Locations",3,"id",wb["Locations"].cell(2,1).value)

    def test_unknown_header_is_not_silently_lost(self):
        with working_directory() as folder:
            wb = load_workbook(self.book)
            wb["Food"].cell(1,1,"invented")
            path = Path(folder)/"bad.xlsx"
            wb.save(path)
            with self.assertRaises(WorkbookError):
                import_workbook(path)

    def test_duplicate_list_index(self):
        wb = load_workbook(self.book)
        ws = wb["OpeningHours"]
        # The first two rows belong to the same owner/field.
        self.assert_bad("OpeningHours",3,"index",ws.cell(2,list(ALL["OpeningHours"]).index("index")+1).value)

    def test_dangling_interval(self):
        self.assert_bad("OpeningIntervals",2,"hours_index",999,expected_field="object_id")

    def test_invalid_nested_interval_reports_actual_cell(self):
        self.assert_bad("OpeningIntervals",2,"end_at","2026-10-17T01:00:00+03:00",expected_field="start_at")

    def test_formula_is_rejected(self):
        self.assert_bad("Transport",2,"price.amount_kopecks","=1+1")

    def test_json_export_is_atomic_and_does_not_overwrite(self):
        with working_directory() as folder:
            target = Path(folder)/"export"
            bad = self.mutate(folder,"Transport",2,"price.amount_kopecks",-1)
            with self.assertRaises(WorkbookError):
                import_to_json(bad,target)
            self.assertFalse(target.exists())
            import_to_json(self.book,target)
            before = {p.name:p.read_bytes() for p in target.iterdir()}
            with self.assertRaises(ValueError):
                import_to_json(self.book,target)
            self.assertEqual(before,{p.name:p.read_bytes() for p in target.iterdir()})
            with self.assertRaises(ValueError):
                export_workbook(ROOT/"data/snapshot",self.book)

    def test_protected_output_is_rejected(self):
        for target in (ROOT/"data/snapshot/new",ROOT/"data/benchmark/new",ROOT/"evaluation/new",ROOT/"runs/new"):
            with self.subTest(target=target), self.assertRaises(ValueError):
                import_to_json(self.book,target)

    def test_cli_check_and_error_diagnostics(self):
        with working_directory() as folder:
            bad = self.mutate(folder,"Food",2,"reservation_required","maybe")
            result = subprocess.run([sys.executable,"-B","scripts/catalog_excel.py","check","--input",str(bad)],
                                    cwd=ROOT,capture_output=True,encoding="utf-8")
            self.assertEqual(2,result.returncode,result.stderr)
            issue = json.loads(result.stdout)["issues"][0]
            self.assertEqual((4,"Food",2,"reservation_required"),(issue["sheet_number"],issue["sheet"],issue["row"],issue["field"]))


if __name__ == "__main__":
    unittest.main()
