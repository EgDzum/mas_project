from datetime import datetime
from unittest import TestCase
from unittest.mock import patch
from types import SimpleNamespace as Row

from .common import LiveRuntime, Limits, LimitExceeded
from .boarding import (
    conditions,
    connection,
    check_boarding,
    install_scheduler,
    interchanges,
)

parse = datetime.fromisoformat


class Budgets(TestCase):
    def setUp(self):
        self.rt = LiveRuntime(
            "offline",
            limits=Limits(llm_attempts=2, tools=1, cost_usd=0.03),
            pricing=dict(
                input_per_million=1, cached_input_per_million=1, output_per_million=1
            ),
        )
        self.rt.split()

    def charge(self, cost):
        self.rt.reserve_llm(100)
        self.rt.record_usage(
            dict(input_tokens=100, output_tokens=1, provider_cost_usd=cost)
        )

    def test_isolation(self):
        rt = self.rt
        self.charge(0.002)
        with rt.research():
            rt.consume("tools")
            self.charge(0.003)
            self.assertEqual(rt.limits.questions, 0)
        rt.consume("tools")
        with self.assertRaises(LimitExceeded), rt.research():
            self.charge(0.004)
            self.charge(0.005)
        self.charge(0.001)
        out = rt.accounting()
        self.assertEqual(out["llm_attempts"], 4)
        self.assertEqual(out["input_tokens"], 400)
        self.assertAlmostEqual(out["cost_usd"], 0.01)
        self.assertAlmostEqual(out["phases"]["research"]["accounted_usd"], 0.007)
        self.assertEqual(rt.counts["llm_attempts"], 2)
        self.assertEqual(out["provider_cost_reports"], 4)
        self.assertTrue(rt.web.closed)

    def test_money(self):
        with self.rt.research():
            self.charge(0.029)
        with self.assertRaisesRegex(LimitExceeded, "cost_reservation"):
            self.rt.reserve_llm(100000)

    def test_unknown(self):
        with self.assertRaises(LimitExceeded), self.rt.research():
            self.rt.mark_unknown_usage()
        self.assertIsNone(self.rt.accounting()["cost_usd"])
        with self.assertRaises(LimitExceeded):
            self.rt.reserve_llm(5)

    def test_clock(self):
        r = self.rt
        start = r.started
        with patch("live.common.time.monotonic", return_value=start + 1) as clock:
            with r.research():
                clock.return_value = start + 11
            self.assertAlmostEqual(r.summary()["seconds"], 1)
            self.assertAlmostEqual(r.accounting()["seconds"], 11)

    def test_real_previous_load(self):
        rt = LiveRuntime(
            "load",
            limits=Limits(llm_attempts=40, cost_usd=0.04),
            pricing=self.rt.pricing,
        )
        rt.split()
        with rt.research():
            for _ in range(35):
                rt.reserve_llm(40)
        self.assertEqual(rt.counts["llm_attempts"], 0)
        for _ in range(40):
            rt.reserve_llm(40)
        self.assertEqual(rt.accounting()["llm_attempts"], 75)


class Boarding(TestCase):
    def test_exact_connection(self):
        from .boarding import match_connections, evaluate_change

        legs = [
            dict(
                service="X",
                origin="A",
                destination="B",
                departure="2026-12-18T07:00+00:00",
                arrival="2026-12-18T08:55+00:00",
            ),
            dict(
                service="Y",
                origin="B2",
                destination="C",
                departure="2026-12-18T09:01+00:00",
                arrival="2026-12-18T12:00+01:00",
            ),
        ]
        changes = [dict(change=True, walking_seconds=120)]
        rail = dict(
            route_ids=["r"], connections=[legs], interchange_screening={"r": changes}
        )

        def match(service):
            return match_connections(
                rail,
                "A",
                "C",
                parse(legs[0]["departure"]),
                parse(legs[-1]["arrival"]),
                [
                    dict(service="X", quote=""),
                    dict(
                        service=service, quote="Gates close 30 minutes before departure"
                    ),
                ],
            )

        self.assertEqual(evaluate_change(match("Y")[0])["shortfall_seconds"], 1560)
        self.assertFalse(match("Z"))
        rail.update(
            route_ids=["r", "s"],
            connections=[legs, legs],
            interchange_screening={"r": changes, "s": changes},
        )
        self.assertFalse(match("Y"))

    def test_cross_border(self):
        rule = conditions(
            "Check-in closes 45 minutes before departure. Boarding closes 15 mins before departure; Minimum connection time: 50 minutes"
        )
        data = connection(
            parse("2026-12-19T23:40+00:00"),
            parse("2026-12-20T01:30+01:00"),
            600,
            rule,
            international=True,
            change=True,
        )
        self.assertEqual(data["gap_seconds"], 3000)
        self.assertEqual(data["shortfall_seconds"], 300)
        self.assertEqual(data["status"], "conflict")
        self.assertEqual(data["latest_arrival"], "2026-12-20T00:45:00+01:00")

    def test_unknown(self):
        a, b = parse("2026-12-18T10:00+01:00"), parse("2026-12-18T10:20+01:00")
        rule = conditions("Please arrive 1 hour before departure")
        self.assertTrue(
            connection(a, b, 0, rule, international=True)["below_recommendation"]
        )
        self.assertEqual(connection(a, b, None, rule, change=True)["status"], "unknown")
        self.assertEqual(
            connection(a, b, 0, rule, international=False)["status"],
            "meets_known_minima",
        )
        self.assertTrue(
            conditions("Check in 10-50 minutes before departure")["unparsed"]
        )

    def test_arrival(self):
        at = parse("2026-12-20T18:12+01:00")
        offer = Row(
            id="t",
            departure_at=at,
            from_station=Row(id="rail"),
            direction="return",
            source=Row(
                original_fields=dict(
                    international=True,
                    direct_service=True,
                    boarding_conditions="Ticket gates close 30 minutes before departure",
                )
            ),
        )
        req = Row(constraints=Row(min_departure_buffer_minutes=10))
        arrival = parse("2026-12-20T18:11+01:00")
        leg = Row(
            type="transfer",
            start_at=parse("2026-12-20T17:10+01:00"),
            end_at=arrival,
            destination_id="rail",
        )
        plan = Row(
            items=[
                leg,
                Row(type="buffer", start_at=arrival, end_at=at, reference_id="rail"),
                Row(
                    id="ret",
                    type="transport",
                    reference_id="t",
                    start_at=at,
                    end_at=parse("2026-12-20T19:30+00:00"),
                ),
            ]
        )

        def result():
            return check_boarding({"transport": Row(items=[offer])}, req, plan)

        self.assertEqual(result().status, "failed")
        leg.end_at = plan.items[1].start_at = parse("2026-12-20T17:42+01:00")
        self.assertEqual(result().status, "passed")
        offer.source.original_fields["boarding_conditions"] = None
        self.assertEqual(result().status, "incomplete")

    def test_scheduler(self):
        from .core import temporal
        from src import temporal as frozen

        original = frozen._Pass
        install_scheduler()
        p = object.__new__(temporal._Pass)
        p.intent = Row(transport=Row(return_id="ret"))
        p.rows = {
            "transport": {
                "ret": Row(
                    source=Row(
                        original_fields=dict(
                            boarding_conditions="Check-in closes 40 minutes before departure"
                        )
                    )
                )
            }
        }
        p.state = Row(
            arrival=parse("2026-12-19T10:00+01:00"),
            departure=parse("2026-12-20T18:12+01:00"),
            buffer_minutes=10,
            cutoff=parse("2026-12-20T18:02+01:00"),
        )
        with patch.object(temporal._Pass.__base__, "structure", return_value=None):
            p.structure()
        self.assertEqual(p.state.buffer_minutes, 40)
        self.assertIs(frozen._Pass, original)
        self.assertIsNot(temporal._Pass, original)

    def test_change(self):
        legs = [
            dict(
                mode="SUBWAY",
                tripId="a",
                endTime="2026-12-18T08:55Z",
                to=dict(stopId="1", name="A"),
            ),
            dict(mode="WALK", duration=120),
            dict(
                mode="RAIL",
                tripId="b",
                startTime="2026-12-18T09:01Z",
                **{
                    "from": dict(stopId="2", name="B", country="GB"),
                    "to": dict(country="FR"),
                },
            ),
        ]
        self.assertEqual(interchanges(legs)[0]["status"], "unknown")
        check = interchanges(legs, {"b": "Gates close 30 minutes before departure"})[0]
        self.assertEqual(check["shortfall_seconds"], 1560)
