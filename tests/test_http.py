"""Exercise the local viewer through its actual CLI and HTTP boundaries."""

from http.client import HTTPConnection
import json
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
import tempfile
from threading import Thread
import unittest
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


def group(title, family="Document workflows"):
    return {"title": title, "family": family, "when": "For documents",
            "template": "Review <b>the document</b>", "skills": [], "keywords": [],
            "prompts": [{"text": "Original <b>literal markup</b>"}]}


class ViewerIntegrationTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.library = Path(directory.name) / "library.json"
        self.server = subprocess.Popen(
            [sys.executable, str(ROOT / "prompt_library.py"), "--library", str(self.library),
             "ui", "--port", "0"], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        self.addCleanup(self.stop_server)
        # Read the subprocess pipe directly to avoid platform-dependent readiness polling.
        ready = Queue()
        reader = Thread(target=lambda: ready.put(self.server.stdout.readline()), daemon=True)
        reader.start()
        try:
            announcement = ready.get(timeout=10)
        except Empty:
            self.fail("Viewer did not announce its listening address")
        address = announcement.strip().removeprefix("Prompt Library: ")
        self.assertIsNotNone(urlsplit(address).port, address)
        self.port = urlsplit(address).port

    def stop_server(self):
        self.server.terminate()
        try:
            self.server.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            self.server.kill()
            self.server.communicate()

    def get(self, target="/", headers=None):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            connection.request("GET", target, headers=headers or {})
            response = connection.getresponse()
            return response.status, response.getheader("Cache-Control"), response.read().decode()
        finally:
            connection.close()

    def test_browse_search_and_switch_archives_over_http(self):
        self.library.write_text(json.dumps({"groups": [
            group("Review a document"), group("Archive a document"), group("Format a document", ""),
        ]}))
        self.library.with_name("library-2026-11.json").write_text(
            json.dumps({"groups": [group("Review November notes")]}))
        status, cache, body = self.get("/?q=document&group=1")
        self.assertEqual((status, cache), (200, "no-store"))
        self.assertIn("3 of 3 groups", body)
        self.assertIn("<h2>Archive a document</h2>", body)
        self.assertIn("Document workflows", body)
        self.assertIn("Original &lt;b&gt;literal markup&lt;/b&gt;", body)
        self.assertIn("Review &lt;b&gt;the document&lt;/b&gt;", body)
        self.assertNotIn("<b>literal markup</b>", body)
        self.assertIn("November 2026", body)
        self.assertIn("<h2>Review November notes</h2>", self.get("/?library=2026-11")[2])
        self.assertIn("No groups match this search.", self.get("/?q=unmatched")[2])

    def test_missing_invalid_and_nonlocal_requests(self):
        self.assertIn("No library yet.", self.get()[2])
        self.library.write_text("{")
        self.assertIn("The library could not be read.", self.get()[2])
        self.assertEqual(self.get("/?library=2099-01")[0], 404)
        self.assertEqual(self.get("/missing")[0], 404)
        self.assertEqual(self.get(headers={"Host": "example.invalid"})[0], 403)
