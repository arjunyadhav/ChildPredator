import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient

from review.api import create_app
from review.core import Demo, Turn, analyze, parse
from review.discord_bot import summarize


class CoreTests(unittest.TestCase):
    def test_formats_and_validation(self):
        for file in Path("fixtures").iterdir():
            with self.subTest(file=file):
                self.assertGreater(len(parse(file.name, file.read_bytes())), 1)
        for name, data in [("a.exe", b"Alex: hi"), ("a.txt", b"bad"), ("a.csv", b"x,y\n1,2"),
                           ("a.json", b"{}"), ("a.txt", b"\xff"), ("a.txt", b"x" * (512 * 1024 + 1))]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                parse(name, data)

    def test_prefix_only(self):
        seen = []

        def scorer(prefix):
            seen.append([turn.text for turn in prefix])
            return 0.65 if len(prefix) == 2 else 0.2

        scorer.mode, scorer.version, scorer.threshold = "test", "test-v1", 0.65
        a, b = Turn("a", "first"), Turn("b", "second")
        before = analyze([a, b, Turn("a", "old")], scorer)
        after = analyze([a, b, Turn("b", "changed")], scorer)
        self.assertEqual(before["timeline"][:2], after["timeline"][:2])
        self.assertEqual(seen[0:3], [["first"], ["first", "second"], ["first", "second", "old"]])
        self.assertEqual(before["first_alert"], 2)

    def test_demo_discord_mock(self):
        content = Path("fixtures/demo.txt").read_text(encoding="utf-8")
        self.assertIn("advisory alert at turn 4", summarize(content))
        self.assertEqual(analyze(parse("demo.txt", content.encode()), Demo())["mode"], "synthetic demo")


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.database = Path(self.directory.name) / "test.sqlite"
        self.app = create_app(self.database, {"alex": "first", "sam": "second"})

    def test_upload_review_isolation_deletion_and_limited_context(self):
        with TestClient(self.app) as alex, TestClient(self.app) as sam:
            self.assertEqual(alex.get("/api/analyses").status_code, 401)
            self.assertEqual(alex.post("/api/login", json={"username": "alex", "password": "wrong"}).status_code, 401)
            self.assertEqual(alex.post("/api/login", json={"username": "alex", "password": "first"}).status_code, 200)
            self.assertEqual(sam.post("/api/login", json={"username": "sam", "password": "second"}).status_code, 200)
            raw = alex.get("/api/demo/fixture").content
            files = {"file": ("chat.txt", raw, "text/plain")}
            self.assertEqual(alex.post("/api/model/analyses", files=files).status_code, 503)
            response = alex.post("/api/demo/analyses", files=files)
            self.assertEqual(response.status_code, 201)
            result = response.json()
            self.assertEqual(result["first_alert"], 4)
            self.assertIn("Stage unavailable", result["timeline"][3]["stage"])
            self.assertEqual(result["timeline"][1]["message"], parse("chat.txt", raw)[1].text)
            self.assertNotIn("message", result["timeline"][0])
            url = "/api/analyses/" + result["id"]
            self.assertEqual(alex.get(url).json(), result)
            self.assertEqual(len(alex.get("/api/analyses").json()), 1)
            self.assertEqual(sam.get("/api/analyses").json(), [])
            self.assertEqual(sam.get(url).status_code, 404)
            finding = url + "/findings/4"
            decision = {"status": "False alarm", "note": "Reviewed privately."}
            self.assertEqual(sam.post(finding, json=decision).status_code, 404)
            self.assertEqual(alex.post(url + "/findings/1", json=decision).status_code, 404)
            self.assertEqual(alex.post(finding, json=decision).json(), decision)
            self.assertEqual(alex.get(url).json()["timeline"][3]["review"], decision)
            self.assertEqual(alex.get("/api/analyses?include_flags=true").json()[0]["flags"][0]["review"], decision)
            spaced = alex.get("/api/demo/spaced-fixture").content
            self.assertEqual(len(parse("spaced.txt", spaced)), 53)
            self.assertEqual(sam.delete(url).status_code, 404)
            self.assertEqual(alex.delete(url).status_code, 204)
            self.assertEqual(alex.get(url).status_code, 404)
            self.assertEqual(alex.post("/api/logout", content=b"").status_code, 200)
            self.assertEqual(alex.get("/api/session").status_code, 401)

    def test_retention(self):
        with TestClient(self.app) as client:
            client.post("/api/login", json={"username": "alex", "password": "first"})
            with closing(sqlite3.connect(self.database)) as connection, connection:
                connection.execute("INSERT INTO analyses VALUES ('old', 'alex', 0, '{}')")
            self.assertEqual(client.get("/api/analyses/old").status_code, 404)

    def test_trained_review_retains_distant_link_without_saving_unrelated_text(self):
        class ExampleModel:
            mode = "trained model"
            version = "test"
            threshold = 0.65

            def review_scores(self, turns):
                return [0.05] * (len(turns) - 1) + [0.9], {len(turns) - 1: [1]}

        app = create_app(self.database, {"alex": "first"}, model=ExampleModel())
        with TestClient(app) as client:
            client.post("/api/login", json={"username": "alex", "password": "first"})
            fixture = client.get("/api/demo/spaced-fixture").content
            response = client.post("/api/model/analyses", files={"file": ("spaced.txt", fixture)})
            self.assertEqual(response.status_code, 201)
            result = response.json()
            saved = client.get("/api/analyses/" + result["id"]).json()
            self.assertEqual(saved["timeline"][-1]["related_turns"], [1])
            self.assertEqual(saved["timeline"][0]["message"], "I could visit on Friday.")
            self.assertNotIn("message", saved["timeline"][10])

    def test_rejected_request(self):
        with TestClient(self.app) as client:
            self.assertEqual(client.post("/api/login", json={"username": "alex", "password": "first"},
                                         headers={"Sec-Fetch-Site": "cross-site"}).status_code, 403)
            client.post("/api/login", json={"username": "alex", "password": "first"})
            url = "/api/demo/analyses"
            self.assertEqual(client.post(url, files={"file": ("chat.txt", b"no separator")}).status_code, 422)
            self.assertEqual(client.post(url, files={"file": ("chat.txt", b"x" * 600000)}).status_code, 413)
