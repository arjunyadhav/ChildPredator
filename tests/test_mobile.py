import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from review.api import create_app


class FamilyRelayTests(unittest.TestCase):
    def test_alert_details_are_optional_and_visible_only_to_the_paired_parent(self):
        def bearer(token):
            return {"Authorization": f"Bearer {token}"}

        with tempfile.TemporaryDirectory() as workspace:
            app = create_app(Path(workspace) / "family.sqlite", {})
            with TestClient(app) as client:
                pair = client.post("/mobile/pair").json()
                other = client.post("/mobile/pair").json()
                parent = bearer(pair["parent_token"])
                child = bearer(pair["child_token"])
                alert = {"app": "Test", "indicators": ["Secrecy language", "Boundary pressure"]}
                self.assertEqual(client.post("/mobile/alerts", json=alert, headers=parent).status_code, 401)
                self.assertEqual(client.get("/mobile/alerts", headers=child).status_code, 401)
                self.assertEqual(client.post("/mobile/alerts", json={**alert, "transcript": "private"}, headers=child).status_code, 422)
                self.assertEqual(client.post("/mobile/alerts", json=alert, headers=child).status_code, 201)
                detailed = {**alert, "preview": "Fictional flagged preview.", "contact": "Test group",
                            "event_id": "00000000-0000-4000-8000-000000000001"}
                # The relay committed this submission, but the phone missed its response.
                self.assertEqual(client.post("/mobile/alerts", json=detailed, headers=child).status_code, 201)
                self.assertEqual(client.post("/mobile/alerts", json=detailed, headers=child).status_code, 201)
                response = client.get("/mobile/alerts", headers=parent)
                self.assertEqual(response.headers["cache-control"], "no-store")
                latest, earliest = response.json()["alerts"]
                self.assertEqual(latest["preview"], detailed["preview"])
                self.assertEqual(latest["contact"], detailed["contact"])
                self.assertIsNone(earliest["preview"])
                self.assertEqual(client.get("/mobile/status", headers=child).status_code, 401)
                self.assertEqual(client.post("/mobile/check-in", headers=parent).status_code, 401)
                self.assertEqual(client.post("/mobile/check-in", headers=child).status_code, 204)
                self.assertGreater(client.get("/mobile/status", headers=parent).json()["last_connected"], 0)
                help_request = {"app": "Help request", "indicators": [], "preview": "Can you help me with this?"}
                self.assertEqual(client.post("/mobile/alerts", json=help_request, headers=child).status_code, 201)
                self.assertEqual(client.get("/mobile/alerts", headers=parent).json()["alerts"][0]["preview"],
                                 help_request["preview"])
                encrypted = {"app": "Help request", "indicators": [], "sealed": "a"*16 + "." + "b"*64}
                self.assertEqual(client.post("/mobile/alerts", json=encrypted, headers=child).status_code, 201)
                newest = client.get("/mobile/alerts", headers=parent).json()["alerts"][0]
                self.assertEqual(newest["sealed"], encrypted["sealed"])
                self.assertIsNone(newest["preview"])
                self.assertEqual(client.post("/mobile/alerts", json={**encrypted, "preview":"private"},
                                             headers=child).status_code, 422)
                self.assertEqual(client.get("/mobile/alerts", headers=bearer(other["parent_token"])).json(), {"alerts": []})
                self.assertEqual(client.delete("/mobile/pair", headers=parent).status_code, 204)
                self.assertEqual(client.post("/mobile/alerts", json=alert, headers=child).status_code, 401)


if __name__ == "__main__":
    unittest.main()
