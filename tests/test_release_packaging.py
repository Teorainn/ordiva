from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from ordiva import __version__
from ordiva.game.server import default_data_dir


ROOT = Path(__file__).resolve().parents[1]


class ReleasePackagingTests(unittest.TestCase):
    def test_project_and_runtime_versions_agree(self):
        project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('version = "0.2.0-alpha.2"', project)
        self.assertEqual(__version__, "0.2.0-alpha.2")

    def test_data_directory_override_wins_for_source_and_frozen_runs(self):
        # default_data_dir resolves a path but does not create it. Using a
        # virtual path keeps this pure and avoids Windows temp-ACL cleanup.
        override = str(ROOT / "build" / "_virtual_data_override")
        with patch.dict("os.environ", {"ORDIVA_DATA_DIR": override}, clear=False):
            self.assertEqual(default_data_dir(), Path(override).resolve())
            with patch.object(sys, "frozen", True, create=True):
                self.assertEqual(default_data_dir(), Path(override).resolve())

    def test_frozen_data_directory_uses_local_app_data(self):
        virtual_local = str(ROOT / "build" / "_virtual_local_app_data")
        with patch.dict("os.environ", {"LOCALAPPDATA": virtual_local}, clear=False):
            with patch.object(sys, "frozen", True, create=True):
                self.assertEqual(default_data_dir(), (Path(virtual_local) / "Ordiva" / "worlds").resolve())

    def test_packaging_entrypoint_defaults_to_local_gui(self):
        path = ROOT / "packaging" / "entrypoint.py"
        spec = importlib.util.spec_from_file_location("_ordiva_release_entrypoint", path)
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
        self.assertEqual(module.arguments([]), ["gui", "--host", "127.0.0.1"])
        self.assertEqual(module.arguments(["colony", "--ticks", "2"]), ["colony", "--ticks", "2"])
        with patch.object(module, "main", return_value=0) as entry:
            self.assertEqual(module.run([]), 0)
            entry.assert_called_once_with(["gui", "--host", "127.0.0.1"])


if __name__ == "__main__":
    unittest.main()
