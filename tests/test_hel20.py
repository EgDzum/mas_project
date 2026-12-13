"""No provider, no paid requests, no new route calls."""
from collections import Counter
import contextlib
from dataclasses import replace
import io
import unittest
from unittest.mock import patch

from benchmark import hel20, proof
from src.contracts import read_json
from src.experiment_contract import settings, hel20_config
from src.helsinki_runs import load_pilot_case, persist_helsinki_run
from src.profiles_v2 import AtomicSimulator, Topic, development_profile
from src.runtime import Runtime, LimitExceeded
from tests.routing_support import scratch


class HEL20(unittest.TestCase):
    def test_blocks(self):
        matrix = hel20.jobs()
        self.assertEqual(len(matrix), 80)
        self.assertEqual(set(matrix), {(s,a) for s in hel20.CASES for a in hel20.ARCH})
        for i in range(4):
            self.assertEqual(set(Counter(a for _,a in matrix[i::4]).values()), {5})
        spec = hel20.protocol()
        self.assertEqual(spec, read_json(hel20.ROOT/"data/benchmark/hel20_protocol.json"))
        self.assertEqual(spec["cap_usd"], "4.00")

    def test_inputs(self):
        seen = set()
        for sid in hel20.CASES:
            cfg, profile = hel20.inputs(sid, "mas")
            _, req = load_pilot_case(cfg, sid)
            self.assertNotEqual(development_profile(), profile)
            self.assertNotIn("smoke", str(req))
            self.assertNotIn(req.notes, seen)
            seen.add(req.notes)
            sim, rt = AtomicSimulator(profile), Runtime(sid)
            self.assertNotEqual(sim.public, profile.target)
            for topic in (Topic.TRAIN,Topic.BREAKFAST,Topic.THEME):
                self.assertEqual(sim.ask(topic,rt)["status"], "answered")
            with self.assertRaises(LimitExceeded):
                sim.ask(Topic.MODE,rt)

    def test_pins_and_cold_start(self):
        cfg,p = hel20.inputs("hel_test_01","single_agent")
        with self.assertRaises(ValueError):
            hel20_config(cfg, "helsinki_smoke_01")
        with self.assertRaises(ValueError):
            settings(dict(cfg, alternative_limit=1),"single_agent")
        with scratch() as root:
            with self.assertRaisesRegex(ValueError,"Different HEL20"):
                persist_helsinki_run(root/"bad",cfg,"single_agent",cfg["scenario"],
                                     hel20.OfflineBoundary(),replace(p,allowed=()))
            for arch in hel20.ARCH:
                _,status,cost = hel20.run_job(root,"hel_test_02",arch,False)
                self.assertEqual((status,cost),("resource_limit",0))
                with self.assertRaises(FileExistsError):
                    hel20.run_job(root,"hel_test_02",arch,False)
                with self.assertRaises(ValueError):
                    hel20.inspect(root,"hel_test_02",arch,True)

    def test_paid_guard(self):
        with patch.object(hel20,"preflight",side_effect=AssertionError), patch.object(hel20,"protocol",return_value=read_json(hel20.ROOT/"data/benchmark/hel20_protocol.json")):
            for args in (["run"],["run","--allow-api"],["run","--budget-usd","4.00"],["collect","--allow-api"]):
                with patch("sys.argv",["benchmark",*args]),contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit):
                        hel20.main()

    def test_certificates(self):
        with contextlib.redirect_stdout(io.StringIO()):
            results = proof.verify()
        self.assertEqual(set(results),set(hel20.CASES))
        self.assertTrue(all(x[2]>=0.70 and x[4]>0 for x in results.values()))
