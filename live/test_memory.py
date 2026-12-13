from datetime import datetime,timezone,timedelta
from tempfile import TemporaryDirectory
from pathlib import Path
import sqlite3,time
from unittest import TestCase
from unittest.mock import patch,Mock
from .transitous import Transitous, ServerUnavailable
from .memory import recent

class LiveMemoryTests(TestCase):
    def test_scoped_review(self):
        from .resume import DraftReview, Blackboard
        board=object.__new__(DraftReview)
        board.agenda={"logistics":["repair"]}
        board.receipts={}
        with patch.object(Blackboard,"activate"):
            for value in (None,False,True):
                if value is not None:
                    board.receipts["v"]={"review":{"snapshot":value}}
                board.activate("verification",None)
                self.assertEqual(bool(board.agenda),not value)
        self.assertFalse(board.clarify())

    def test_age(self):
        now=datetime.now(timezone.utc)
        self.assertTrue(recent(now.isoformat(),now))
        for hours in (-1,24,72):
            self.assertFalse(recent((now-timedelta(hours=hours)).isoformat(),now))

    def test_no_sixty_cap(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            remote=Transitous(root,online=True)
            with patch("live.transitous.build_opener") as opener:
                reply=opener.return_value.open.return_value.__enter__.return_value
                reply.read.return_value=b'[]'
                reply.status=200
                remote.get("v1/geocode",dict(text="A"))
                db=sqlite3.connect(root/"transitous.sqlite")
                with db:
                    db.execute("update calls set until_ts=0")
                    db.executemany("insert into calls values (?,?,0,NULL)",[("b",time.time())]*65)
                remote.get("v1/geocode",dict(text="B"))
                remote.get("v1/geocode",dict(text="B"))
                self.assertEqual(remote.calls,2)
                self.assertEqual(remote.hits,1)
                with db:db.execute("update calls set until_ts=?",(time.time()+300,))
                db.close()
                with self.assertRaises(ServerUnavailable):
                    remote.get("v1/geocode",dict(text="C"))
