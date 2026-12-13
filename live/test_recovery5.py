from unittest import TestCase
from .agent import source_index
from .geo import city_key, matches_address
from .offers import witness_hours, witnessed_date


class RecoveryTests(TestCase):
    def test_source_reference(self):
        sources = {"1": "https://one.example", "2": "https://two.example"}
        self.assertEqual(source_index("1", "Title", sources), "1")
        self.assertEqual(source_index("", sources["2"], sources), "2")
        for value in ("2", sources["2"], "https://other.example"):
            with self.assertRaises(ValueError):
                source_index("1", value, sources)

    def test_address(self):
        tags = {"addr:city":"Wien", "addr:postcode":"1010", "addr:street":"Ring", "addr:housenumber":"1A"}
        self.assertEqual(city_key("Vienna"), city_key("Wien"))
        self.assertTrue(matches_address("Ring 1 a, 1010 Vienna", tags))
        for value in ("Ring 1", "Ring 1B", "Ring 1A, 1020 Vienna", "Ring 1A, Paris"):
            self.assertFalse(matches_address(value, tags))

    def test_hours(self):
        row = dict(date="2026-12-18", start="09:00", end="18:00", quote="Mo bis Fr 09:00 bis 18:00")
        witness_hours(row)
        with self.assertRaises(ValueError):
            witness_hours(dict(row, date="2026-12-20"))
        with self.assertRaises(ValueError):
            witnessed_date("zondag 13 december 2026", "2027-02-17")
