"""Run in the project venv. No model or HTTP calls are permitted."""
from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase, main

from engine import (read, save, run, replay, dialog, SESSIONS, MARK, ARCH)
from src.offline import deny_network
from src.profiles_v2 import PublicProfile
from src.runtime import Runtime, Limits
from benchmark.hel20 import OfflineBoundary

class TestResearch(TestCase):
    @classmethod
    def setUpClass(cls):
        deny_network()
        SESSIONS.mkdir(exist_ok=True)

    def test_planner_boundary(self):
        for arch in ARCH:
            for preset in [True,False]:
                with self.subTest(arch=arch,preset=preset), TemporaryDirectory(dir=SESSIONS) as temp:
                    d=Path(temp)
                    save(d/"job.json",dict(arch=arch))
                    req=read(MARK)["hel_test_01"]
                    if not preset:req.update(id="personal",notes="Art and museums",preferences=dict(pace="moderate",interests=["art"]))
                    save(d/"request.json",req)
                    client=OfflineBoundary()
                    run(d,client)
                    self.assertTrue(client.reached)
                    self.assertEqual(read(d/"result.json")["status"],"resource_limit")

    def test_revise(self):
        from engine import archive
        from revision import revise
        d=archive("hel_test_01","blackboard",1)
        plan=read(d/"result.json")["snapshot_plans"][0]
        request=read(d/"request.json")
        meal=next(e for e in plan["items"] if e["type"]=="meal")
        revised=revise(request,plan,notes="Больше прогулок",budget=610,pace="moderate",
                       walking=120,required=[],replace=[meal["id"]],answers={})
        self.assertIn(meal["reference_id"],revised["notes"])
        self.assertIn("предложить замену",revised["notes"])
        self.assertEqual(request,read(d/"request.json"))
        self.assertEqual(revised["budget_minor"],61000)
        for arch in ARCH:
            with TemporaryDirectory(dir=SESSIONS) as temp:
                job=Path(temp)
                save(job/"job.json",dict(arch=arch))
                save(job/"request.json",revised)
                client=OfflineBoundary()
                run(job,client)
                self.assertTrue(client.reached)

    def test_dialog(self):
        with TemporaryDirectory(dir=SESSIONS) as temp:
            d=Path(temp)
            rt=Runtime("dry",d/"events.jsonl",Limits(questions=3))
            user=dialog(d,PublicProfile())
            save(d/"reply1.json","train")
            self.assertEqual(user.ask("intercity",rt)["answer"],"train")
            self.assertEqual(read(d/"ask1.json")["topic"],"intercity")
            self.assertEqual(user.public.intercity,("train",))
            self.assertTrue(user.ask("intercity",rt)["already_answered"])
            self.assertEqual(rt.counts["questions"],1)
            save(d/"reply2.json",None)
            self.assertEqual(user.ask("cuisine",rt)["status"],"unknown")

    def test_replay(self):
        for args in [("hel_test_01","blackboard",1),("hel_test_03","no_verifier",1),("hel_test_03","no_questions",2)]:
            replay(*args)

if __name__=="__main__":main()
