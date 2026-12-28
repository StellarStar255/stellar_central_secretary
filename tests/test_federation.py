import secrets
import tempfile
from secretary.mobile import digest
import unittest
from unittest.mock import patch
from secretary.server import Service
from secretary.federation import remote, valid_endpoint


class FederationTests(unittest.TestCase):
    def setUp(self):
        self.a, self.b, self.c = [self.make() for _ in range(3)]
        self.a.manage("create", {"name": "Orchid"})
        self.c.manage("create", {"name": "Orchid"})
        self.a.mobile.enable(advertise=False, bind="127.0.0.1")
        self.key = self.a.mobile.service.archive.add(
            "Star atlas", "Orchid constellation"
        )[0]
        self.ref = {
            "group": self.a.group["id"],
            "source": self.a.mobile.state["server_id"],
            "query": "Orchid",
        }

    def make(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        service = Service(tmp.name)
        self.addCleanup(service.close)
        service.archive.configure("codex", False)
        return service.mobile.federation

    def invite(self):
        with patch("secretary.mobile.addresses", return_value=["127.0.0.1"]):
            return self.a.invite_code()["code"]

    def pair(self):
        code = self.invite()
        with self.assertRaises(ValueError):
            self.c.start(code)
        request = self.b.start(code)
        pending = self.a.status()["pending"][0]
        self.assertEqual(pending["code"], request["code"])
        with self.assertRaises(PermissionError):
            self.b.finish(request["id"])
        with self.assertRaises(ValueError):
            self.b.start(code)
        self.a.manage("decide", dict(self.ref, id=pending["id"], approve=True))
        self.b.finish(request["id"])
        return self.b.member(self.ref)

    def test_read_only(self):
        peer = self.pair()
        for route, payload in [
            ("/chats", None),
            ("/ingest", {}),
            ("/federation/answer", {}),
            ("/model-privacy", None),
            ("/items/" + self.key + "/metadata", {}),
        ]:
            with self.assertRaises(PermissionError):
                remote(peer, route, payload)
        self.assertEqual(self.b.query(self.ref)["items"][0]["id"], self.key)
        self.assertIn(
            "constellation",
            self.b.local("detail", dict(self.ref, id=self.key))["item"]["text"],
        )
        key = self.a.mobile.service.archive.add(
            "Sky.txt", filename="Sky.txt", data=b"fixture"
        )[0]
        path = self.b.local("detail", dict(self.ref, id=key))["item"]["attachments"][0][
            "path"
        ]
        self.assertEqual(
            remote(peer, path, output=lambda stream, size: stream.read(size)),
            b"fixture",
        )
        self.a.manage("revoke", dict(self.ref, id=self.a.status()["readers"][0]["id"]))
        with self.assertRaises(PermissionError):
            self.b.query(self.ref)
        self.assertFalse(self.b.cache)

    def test_offline(self):
        self.pair()
        self.b.query(self.ref)
        self.a.mobile.stop()
        self.assertTrue(self.b.query(self.ref)["cached"])
        with self.assertRaises(ValueError):
            self.b.query(dict(self.ref, query="new"))
        self.b.manage("leave", dict(self.ref, confirmed=True))
        self.assertFalse(self.b.cache)
        with self.assertRaises(ValueError):
            self.b.query(self.ref)

    def test_answer(self):
        self.pair()
        body = dict(
            self.ref,
            source="local",
            items=[dict(source=self.ref["source"], id=self.key)],
            question="Which constellation?",
        )
        with patch("secretary.ai.run", return_value="Orchid [1]") as run:
            with self.assertRaises(ValueError):
                self.b.local("ask", body)
            with self.assertRaises(ValueError):
                self.b.local("ask", dict(body, confirmed=True))
            run.assert_not_called()
            body.update(
                confirmed=True, fingerprint=self.b.local("model", body)["fingerprint"]
            )
            self.assertEqual(self.b.local("ask", body)["answer"], "Orchid [1]")
            self.assertIn("constellation", run.call_args.args[0])
            with patch("secretary.company_ai.restricted", return_value=True):
                with self.assertRaises(ValueError):
                    self.b.local("ask", body)
            run.assert_called_once()

    def test_pin(self):
        peer = self.pair()
        with self.assertRaisesRegex(PermissionError, "身份"):
            remote(dict(peer, pin="0" * 64), "/federation/status")
        for url in [
            "http://10.1.1.1:1",
            "https://example.org:123",
            "https://10.1.1.1:3/foo",
        ]:
            with self.assertRaises(ValueError):
                valid_endpoint(url)

    def test_phone_answer_requires_current_consent(self):
        peer = self.pair()
        m = self.a.mobile
        token = secrets.token_urlsafe(48)
        phone = dict(peer, credential=token)
        m.state["devices"]["phone"] = dict(
            name="Atlas", created="fixture", hash=digest(token)
        )
        result = remote(phone, "/federation/search", dict(query="Orchid"))
        self.assertEqual(result["items"][0]["id"], self.key)
        entry = remote(phone, "/federation/evidence", dict(query="Orchid", id=self.key))
        grant = remote(phone, "/model-privacy")
        body = dict(
            sources=[dict(entry, source="Atlas")],
            question="Where?",
            confirmed=True,
            fingerprint=grant["fingerprint"],
        )
        with patch("secretary.ai.run", return_value="Orchid [1]") as run:
            with self.assertRaises(PermissionError):
                remote(phone, "/federation/answer", body)
            remote(
                phone,
                "/model-privacy",
                dict(approved=True, fingerprint=grant["fingerprint"]),
            )
            with self.assertRaises(ValueError):
                remote(phone, "/federation/answer", dict(body, fingerprint="stale"))
            self.assertEqual(
                remote(phone, "/federation/answer", body)["answer"], "Orchid [1]"
            )
            remote(phone, "/model-privacy", dict(approved=False))
            with self.assertRaises(PermissionError):
                remote(phone, "/federation/answer", body)
            run.assert_called_once()

    def test_pin_mismatch_does_not_use_cache(self):
        peer = self.pair()
        self.b.query(self.ref)
        peer["pin"] = "0" * 64
        with self.assertRaises(PermissionError):
            self.b.query(self.ref)
        self.assertFalse(self.b.cache)

    def test_expired_invite(self):
        code = self.invite()
        self.a.invite = (self.a.invite[0], 0)
        with self.assertRaises(ValueError):
            self.b.start(code)
        self.assertFalse(self.a.status()["pending"])

    def test_detail_revocation_invalidates_all_queries_before_disconnect(self):
        self.pair()
        for q in ("Orchid", "atlas"):
            self.b.query(dict(self.ref, query=q))
        self.a.manage("revoke", dict(self.ref, id=self.a.status()["readers"][0]["id"]))
        with self.assertRaises(PermissionError):
            self.b.local("detail", dict(self.ref, id=self.key))
        self.a.mobile.stop()
        with self.assertRaises(ValueError):
            self.b.query(self.ref)
        self.assertFalse(self.b.cache)

    def test_removed_source_does_not_return_late_detail(self):
        self.pair()

        def remove(*args):
            self.b.manage("remove", dict(self.ref, id=self.ref["source"]))
            return {"item": {"text": "late"}}

        with patch("secretary.federation.remote", side_effect=remove):
            with self.assertRaises(ValueError):
                self.b.local("detail", dict(self.ref, id=self.key))

    def test_late_response_cannot_replace_new_snapshot(self):
        self.pair()

        def first(*args):
            with patch(
                "secretary.federation.remote", return_value={"items": [], "time": 2}
            ):
                self.b.query(self.ref)
            return {"items": [], "time": 1}

        with patch("secretary.federation.remote", side_effect=first):
            self.b.query(self.ref)
        self.a.mobile.stop()
        self.assertEqual(self.b.query(self.ref)["time"], 2)

    def test_query_started_before_rejection_cannot_refill_snapshot(self):
        self.pair()

        def first(*args):
            with patch("secretary.federation.remote", side_effect=PermissionError):
                with self.assertRaises(PermissionError):
                    self.b.query(self.ref)
            return {"items": [], "time": 1}

        with patch("secretary.federation.remote", side_effect=first):
            with self.assertRaises(ValueError):
                self.b.query(self.ref)
        self.assertFalse(self.b.cache)

    def test_bidirectional_pairing_has_independent_revocation(self):
        self.pair()
        self.b.mobile.enable(advertise=False, bind="127.0.0.1")
        with patch("secretary.mobile.addresses", return_value=["127.0.0.1"]):
            request = self.a.start(self.b.invite_code()["code"])
        reader = self.b.status()["pending"][0]["id"]
        self.b.manage("decide", dict(self.ref, id=reader, approve=True))
        self.a.finish(request["id"])
        reverse = dict(self.ref, source=self.b.mobile.state["server_id"])
        self.assertEqual(self.a.query(reverse)["items"], [])
        self.b.query(self.ref)
        self.b.manage("revoke", dict(self.ref, id=reader))
        with self.assertRaises(PermissionError):
            self.a.query(reverse)
        self.a.mobile.stop()
        self.assertTrue(self.b.query(self.ref)["cached"])

    def test_resume_and_query_cache_bound(self):
        self.pair()
        for i in range(22):
            self.b.query(dict(self.ref, query="Moon " + str(i)))
        self.assertEqual(len(self.b.cache), 20)
        self.a.mobile.stop()
        with self.assertRaises(ValueError):
            self.b.query(dict(self.ref, query="Moon 0"))
        self.assertTrue(self.b.query(dict(self.ref, query="Moon 21"))["cached"])
        self.a.mobile.enable(advertise=False, bind="127.0.0.1")
        self.assertEqual(self.b.query(self.ref)["items"][0]["id"], self.key)

    def test_revoked_file_cannot_start_stream_or_leave_snapshot(self):
        peer = self.pair()
        self.b.query(self.ref)
        key = self.a.mobile.service.archive.add(
            "Atlas.txt", filename="Atlas.txt", data=b"alpha"
        )[0]
        self.a.manage("revoke", dict(self.ref, id=self.a.status()["readers"][0]["id"]))
        with self.assertRaises(PermissionError):
            self.b.fetch(
                self.ref,
                peer,
                "/items/" + key + "/files/base/original",
                output=lambda *_: self.fail("download"),
            )
        self.assertFalse(self.b.cache)

    def test_removed_source_stops_answer(self):
        self.pair()
        body = dict(
            self.ref,
            source="local",
            items=[dict(source=self.ref["source"], id=self.key)],
            question="Which?",
            confirmed=True,
        )
        body["fingerprint"] = self.b.local("model", body)["fingerprint"]

        def remove(*args):
            self.b.manage("leave", dict(self.ref, confirmed=True))
            return dict(item_id=self.key, title="Atlas", excerpt="Orchid")

        with patch("secretary.federation.remote", side_effect=remove), patch(
            "secretary.ai.run"
        ) as model:
            with self.assertRaises(ValueError):
                self.b.local("ask", body)
            model.assert_not_called()

    def test_isolation_under_concurrent_requests(self):
        from concurrent.futures import ThreadPoolExecutor

        self.pair()
        other = self.a.mobile.service.archive.add("Ocean", "Coral reef")[0]
        queries = [("Orchid", self.key), ("Coral", other)] * 8

        def run(pair):
            q, key = pair
            self.assertEqual(
                [x["id"] for x in self.b.query(dict(self.ref, query=q))["items"]], [key]
            )

        with ThreadPoolExecutor(2) as pool:
            list(pool.map(run, queries))
