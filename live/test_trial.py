"""Offline checks for trial receipts and read-only search controls."""

from unittest import TestCase
from .browser import guard
from .offers import converted_price, witness_hours


class TrialTests(TestCase):
    def test_decline(self):
        guard("click", "e2", "", ['button "Continue without Accepting" [ref=e2]'])
        with self.assertRaises(ValueError):
            guard("click", "e2", "", ['button "Accept All" [ref=e2]'])

    def test_calendar_only(self):
        for ref in ("f1e2", "e2"):
            line = f'button "Add return journey, open calendar" [ref={ref}]: Add return'
            self.assertEqual(guard("click", ref, "", [line]), line)
            for verb in ("Add ticket", "Reserve", "Buy", "Add to cart"):
                with self.assertRaises(ValueError):
                    guard("click", ref, "", [line.replace("Add return journey", verb)])

    def test_passengers(self):
        line = """'img "Passengers: 1 adult selected, Increase by one" [ref=e2]'"""
        self.assertEqual(guard("click", "e2", "", [line]), line)
        quantity = """'textbox "Passengers: 1 adult selected" [ref=e4]': "1" """
        guard("fill", "e4", "2", [quantity.strip()])
        with self.assertRaises(ValueError):
            guard("fill", "e4", "text", [quantity.strip()])
        lines = [
            'region "1 adult, Select passengers" [ref=e1]:',
            line,
            'button "OK" [ref=e3]',
        ]
        self.assertEqual(guard("click", "e3", "", lines), lines[-1])
        for bad in (lines[1:], [lines[0], "Payment details", lines[-1]]):
            with self.assertRaises(ValueError):
                guard("click", "e3", "", bad)

    def test_currency(self):
        p = dict(currency="GBP", fx=dict(base="EUR", currency="GBP", rate="0.83505"))
        total, fx = converted_price("€14", p)
        self.assertEqual((total, fx["original_minor"]), (1170, 1400))
        self.assertEqual(converted_price("£14", p), (1400, None))
        for price in ("CAD 14", "US$14", "14"):
            with self.assertRaises(ValueError):
                converted_price(price, p)

    def test_multilingual_hours(self):
        for quote, start, end in [
            ("Jeudi au Samedi,de 12h à 14h", "12:00", "14:00"),
            ("Mardi au Samedi,de 18h30 à minuit", "18:30", "00:00"),
            ("open Tuesday to Sunday, from 10am to 6.30pm", "10:00", "18:30"),
        ]:
            h = dict(date="2026-12-18", quote=quote, start=start, end=end)
            witness_hours(h)
            for error in (dict(end="21:00"), dict(date="2026-12-21")):
                with self.assertRaises(ValueError):
                    witness_hours(h | error)
