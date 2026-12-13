import unittest
from unittest.mock import patch

from benchmark import hel5 as h
from src.contracts import read_json
from src.experiments import load_config
from src.llm import ScriptedClient
from src.runtime import LimitExceeded
from tests import test_blackboard as board, flat_control
from tests.routing_support import FIXTURES


class ExtensionTests(unittest.TestCase):
    def test_schedule(self):
        self.assertEqual(h.sample(), tuple("hel_test_" + x for x in ("03","05","12","11","19")))
        expected = {(s,v,r) for s in h.sample() for v in h.ALL for r in (1,2,3)
                    if r > 1 or v in (h.NQ,h.NV)}
        self.assertEqual(set(h.jobs()),expected)
        self.assertEqual(len(set(h.name(*j) for j in h.jobs())),70)
        self.assertEqual(h.jobs(),[tuple(j) for j in read_json(h.LOCK)['jobs']])
        self.assertEqual(h.CAP,h.Decimal('3.50'))

    def exercise(self,variant):
        board.BoardTests.setUp(self)
        cfg = load_config("configs/helsinki.openrouter-blackboard-flash.toml")
        self.http.records.update(read_json(FIXTURES / "flash_return_http.json"))
        batches = flat_control.actions(board.actions())
        batches[7][0][1]["after_review"] = "done"
        batches[1][0][1]["conflicts"] = [dict(subject="places", issue="tradeoff", change="compare")]
        if variant==h.NV:
            batches=batches[:-2]

        class Limited(ScriptedClient):
            def generate(self,*args,**kwargs):
                if len(self.requests)>=len(batches):
                    raise LimitExceeded("end_fixture")
                return super().generate(*args,**kwargs)

        client=Limited(board.responses(batches))
        path=self.home/variant/'full'
        path.parent.mkdir()
        original=h.board.Blackboard
        with patch("src.routing.evidence.RoutingDataset.load",return_value=self.graph), h.isolated(variant):
            res=h.base.persist_helsinki_run(path,cfg,"blackboard",self.req.id,client,self.profile,
                                            valhalla_client=self.http,run_id=path.parent.name)
        self.assertIs(h.board.Blackboard,original)
        events=h.journal(path)
        self.assertEqual(res["resources"]["submitted_snapshot_feasible_count"],1,str(events[-3:])[:550])
        with h.isolated(variant,replay=True):
            self.assertEqual(h.base.replay_helsinki_run(path,cfg,self.profile),read_json(path/'evaluation.json'))
        return events,path,cfg

    def test_no_questions(self):
        events,path,_=self.exercise(h.NQ)
        self.assertFalse(read_json(path/'candidates.json')['revealed'])
        self.assertTrue(any(e['kind']=='verification_receipt' for e in events))
        self.assertFalse(any(e.get('name')=='ask_user' for e in events))
        with h.isolated(h.NQ):
            self.assertFalse(h.board.Blackboard.clarify(None,early=True))
            self.assertFalse(h.board.Blackboard.clarify(None))

    def test_no_verifier(self):
        events,path,cfg=self.exercise(h.NV)
        self.assertFalse(any(e['actor']=='verification' for e in events))
        receipt=next(e for e in events if e['kind']=='program_receipt')
        receipt['binding']=None
        with patch('benchmark.hel5.journal',return_value=events),h.isolated(h.NV,replay=True):
            with self.assertRaises(ValueError):
                h.base.replay_helsinki_run(path,cfg,self.profile)
