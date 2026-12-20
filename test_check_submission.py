import unittest
import tempfile
import os
import subprocess
import sys

class TestCheckSubmission(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.TemporaryDirectory()
        self.pack_path = self.test_dir.name
        # Path to check_submission.py in the same directory or relative
        self.script_path = os.path.join(os.path.dirname(__file__), "check_submission.py")

    def tearDown(self):
        self.test_dir.cleanup()

    def _create_all_items(self, pack_dir):
        items = [
            "presentation.pdf",
            "mandates/planner.md",
            "mandates/builder.md",
            "mandates/checker.md",
            "FACTORY.md",
            "README.md",
            "stage-1/app.py",
            "stage-1/Dockerfile",
            "stage-1/RUN.md",
            "room.json",
            "usage.json",
            "demo.mp4"
        ]
        for item in items:
            full_path = os.path.join(pack_dir, item)
            os.makedirs(os.path.dirname(full_path), exist_ok=True)
            with open(full_path, "w") as f:
                f.write("test content")

    def test_all_present(self):
        self._create_all_items(self.pack_path)
        res = subprocess.run(
            [sys.executable, self.script_path, self.pack_path],
            capture_output=True,
            text=True
        )
        self.assertEqual(res.returncode, 0)
        self.assertIn("PRESENT 12/12", res.stdout)
        self.assertNotIn("MISSING", res.stdout)

    def test_some_missing(self):
        # Create only a few items
        os.makedirs(os.path.join(self.pack_path, "mandates"), exist_ok=True)
        with open(os.path.join(self.pack_path, "README.md"), "w") as f:
            f.write("hello")

        res = subprocess.run(
            [sys.executable, self.script_path, self.pack_path],
            capture_output=True,
            text=True
        )
        self.assertEqual(res.returncode, 1)
        self.assertIn("PRESENT 1/12", res.stdout)
        self.assertIn("MISSING: presentation.pdf", res.stdout)

if __name__ == "__main__":
    unittest.main()
