from __future__ import annotations

import re
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class AgentWorkflowContractTests(unittest.TestCase):
    """Keep the standing work instructions usable after a context reset."""

    def read(self, name: str) -> str:
        return (ROOT / name).read_text(encoding="utf-8")

    def test_root_handoff_files_exist_and_are_linked(self):
        for name in ("AGENTS.md", "CHANGELOG.md", "TODO.md"):
            with self.subTest(name=name):
                self.assertTrue((ROOT / name).is_file(), name)
                self.assertTrue(self.read(name).strip(), name)
        readme = self.read("README.md")
        for name in ("AGENTS.md", "CHANGELOG.md", "TODO.md"):
            self.assertIn(f"({name})", readme)

    def test_instructions_require_upstream_fetch_and_current_evidence(self):
        agents = self.read("AGENTS.md")
        for phrase in (
            "git fetch origin llm/chatgpt",
            "git rev-parse FETCH_HEAD",
            "CHANGELOG.md",
            "TODO.md",
            "README.md",
            "build_release.ps1",
            "verify_release.py",
        ):
            self.assertIn(phrase, agents)
        todo = self.read("TODO.md")
        self.assertIn("尚未完成", todo)
        self.assertIn("GitHub Actions", todo)

    def test_workflow_matches_local_build_and_uses_minimal_permissions(self):
        workflow = self.read(".github/workflows/ci.yml")
        for phrase in (
            "pull_request:",
            "workflow_dispatch:",
            "ubuntu-24.04",
            "windows-2025",
            "v[0-9]+.[0-9]+.[0-9]+-*",
            "llm/deepseek-v[0-9]+.[0-9]+.[0-9]+-*",
            "uv sync --locked --group build",
            "python -m unittest discover -s tests -t . -q",
            "build_release.ps1",
            "verify_release.py",
            "digest-mismatch: error",
            "sha256sum --check SHA256SUMS.txt",
            "permissions: {}",
            "contents: write",
        ):
            self.assertIn(phrase, workflow)
        self.assertNotIn("pull_request_target:", workflow)
        self.assertNotIn("${{ secrets.", workflow)
        self.assertIn("$version = $env:PROJECT_VERSION", workflow)
        self.assertNotIn('$version = "${{ steps.project.outputs.version }}"', workflow)

    def test_every_external_action_is_pinned_to_a_full_commit(self):
        workflow = self.read(".github/workflows/ci.yml")
        uses = re.findall(r"^\s*-?\s*uses:\s*(\S+)", workflow, re.MULTILINE)
        self.assertTrue(uses)
        for action in uses:
            with self.subTest(action=action):
                if action.startswith("./"):
                    continue
                self.assertRegex(action, r"^[^@]+@[0-9a-f]{40}$")

    def test_tracked_audit_dumps_are_not_part_of_the_delivery(self):
        ignored = self.read(".gitignore")
        self.assertIn("ordiva-audit-*/", ignored)
        if not (ROOT / ".git").exists():
            self.skipTest("source archive has no Git index")
        result = subprocess.run(
            ["git", "ls-files", "--", ":(glob)ordiva-audit-*", "tests/.tmp-test/**"],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True,
        )
        self.assertEqual(result.stdout.strip(), "")


if __name__ == "__main__":
    unittest.main()
