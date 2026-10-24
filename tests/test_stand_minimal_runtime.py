"""Run with stdlib unittest in a base-only installation, without pytest or ML."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from product_search.core.settings import Settings
from product_search.main import build_application
from product_search.search.stand_contracts import StandError


class MinimalStandRuntime(unittest.TestCase):
    def test_unconfigured_stand_reaches_closed_admission_without_io_or_ml(self):
        before = set(sys.modules)
        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(
                "127.0.0.1",
                8001,
                "postgresql+psycopg://unused@127.0.0.1:1/unused",
                Path(directory),
                Path(__file__).resolve().parents[1],
            )
            with (
                patch.dict("os.environ", {"MVP_MODE": "stand"}, clear=True),
                patch("sqlalchemy.create_engine", side_effect=AssertionError("Unexpected SQL")),
                patch("subprocess.Popen", side_effect=AssertionError("Unexpected child")),
            ):
                try:
                    with self.assertRaises(StandError) as raised:
                        build_application(settings)
                except ImportError:
                    self.fail("Base installation cannot reach the stand admission check")
                self.assertEqual(raised.exception.code, "STAND_NOT_READY")
        imported = set(sys.modules) - before
        self.assertFalse({"torch", "transformers", "open_clip"} & imported)

    def test_base_installation_can_load_the_complete_migration_graph(self):
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        root = Path(__file__).resolve().parents[1]
        config = Config()
        config.set_main_option("script_location", str(root / "migrations"))
        try:
            revisions = tuple(ScriptDirectory.from_config(config).walk_revisions())
        except ImportError:
            self.fail("Base installation cannot load its migration dependencies")
        self.assertEqual(revisions[0].revision, "0011_local_test_stand_v1")
        self.assertEqual(revisions[-1].revision, "0001_initial_empty_schema")

    def test_isolated_worker_keeps_installed_inventory_and_source_path_unique(self):
        import subprocess

        root = Path(__file__).resolve().parents[1]
        probe = r"""
import runpy
import sys
from pathlib import Path
root = Path(sys.argv[1])
paths = [str(root / 'src'), str(root)]
# Reproduce an editable install that has already added src to sys.path.
sys.path[:] = paths + [entry for entry in sys.path if entry not in paths]
from services.candidate_i.bootstrap import installed_inventory
import product_search.infrastructure.stand_composition as composition
before = installed_inventory()
def inspect_worker(*args):
    assert sys.path.count(str(root / 'src')) == 1, 'Worker duplicates editable source path'
    assert sys.path[:2] == paths, 'Verified source paths must take precedence'
    assert installed_inventory() == before, 'Worker changed the pinned package inventory'
    assert not {'torch', 'transformers', 'open_clip'} & set(sys.modules)
composition.worker_main = inspect_worker
script = root / 'scripts/run_stand_worker.py'
sys.argv = [str(script), 'synthetic-control', '0' * 64]
runpy.run_path(str(script), run_name='__main__')
"""
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-c", probe, str(root)],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
