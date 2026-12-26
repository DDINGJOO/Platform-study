import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().with_name("mask-check.py")


class GitMaskTest(unittest.TestCase):
    def test_checks_published_link_text_without_following_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            repo.mkdir()
            # pre-commit 안에서 실행해도 임시 저장소의 인덱스를 쓴다.
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

            def git(*args):
                subprocess.run(["git", *args], cwd=repo, env=env, check=True)

            git("init", "-q")
            extra = root / "extra"
            extra.write_text("private-marker\nexternal-marker\n")
            (root / "outside").write_text("external-marker")
            (repo / "docs").mkdir()
            (repo / "docs/page").write_text("private-marker")
            (repo / "alias").symlink_to("docs", target_is_directory=True)
            (repo / "external").symlink_to("../outside")
            (repo / "broken").symlink_to("missing-private-marker")
            (repo / "private-marker-link").symlink_to("docs/page")
            git("add", ".")
            for mode in ("--all", "--staged"):
                with self.subTest(mode=mode):
                    run = subprocess.run(
                        [sys.executable, SCRIPT, mode, "--extra", extra],
                        cwd=repo, env=env, capture_output=True, text=True,
                    )
                    self.assertEqual(run.returncode, 1)
                    self.assertEqual(run.stderr, "")
                    for name in ("broken", "docs/page", "private-marker-link"):
                        self.assertIn(f"[{name}]", run.stdout)
                    self.assertNotIn("external-marker", run.stdout)
                    self.assertEqual(run.stdout.count("[조직]"), 2)
                    self.assertIn("[경로·조직]", run.stdout)


if __name__ == "__main__":
    unittest.main()
