"""HTTP checks with an in-memory mail capture. No external messages."""

from unittest import TestCase
from unittest.mock import patch
import tempfile
import commerce
from app import app
from fastapi.testclient import TestClient


class VerificationTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(commerce, "DB", tmp.name + "/auth.db"))
        self.mail = self.enterContext(
            patch("verification.deliver", return_value="email")
        )
        commerce.init()
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.data = dict(
            email="demo@example.com",
            password="test-pass-123",
            profile={"address": "Flat 22 Demo road"},
        )

    def start(self, action="signup"):
        r = self.client.post("/api/" + action, json=self.data)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertNotIn("token", r.json())
        return dict(challenge=r.json()["challenge"], code=self.mail.call_args.args[1])

    def test_guest_blocked(self):
        self.assertEqual(self.client.post("/api/eval/token", json={}).status_code, 404)
        for path in [
            "/api/tools/place_order",
            "/api/chat",
            "/api/tools/add_to_cart",
            "/mcp",
        ]:
            for header in [{}, {"Authorization": "Bearer old-guest"}]:
                self.assertEqual(
                    self.client.post(path, headers=header, json={}).status_code, 401
                )

    def test_verification_and_logout(self):
        proof = self.start()

        def verify(p):
            return self.client.post("/api/verify", json=p)

        self.assertEqual(
            verify(
                dict(proof, code=str((int(proof["code"]) + 1) % 1000000).zfill(6))
            ).status_code,
            400,
        )
        h = {"Authorization": "Bearer " + verify(proof).json()["token"]}
        self.assertEqual(verify(proof).status_code, 400)
        self.assertEqual(self.client.get("/api/me", headers=h).status_code, 200)
        self.client.post("/api/logout", headers=h)
        self.assertEqual(self.client.get("/api/me", headers=h).status_code, 401)
        self.assertEqual(
            self.client.post(
                "/api/login", json=dict(self.data, password="incorrect")
            ).status_code,
            400,
        )
        self.assertIn("token", verify(self.start("login")).json())

    def test_expired(self):
        proof = self.start()
        with commerce.transaction() as db:
            db.execute("UPDATE challenges SET expires=0")
        self.assertEqual(self.client.post("/api/verify", json=proof).status_code, 400)

    def test_lock(self):
        proof = self.start()
        for _ in range(5):
            wrong = dict(
                proof, code="999999" if proof["code"] != "999999" else "111111"
            )
            self.assertEqual(
                self.client.post("/api/verify", json=wrong).status_code, 400
            )
        self.assertEqual(self.client.post("/api/verify", json=proof).status_code, 400)
