"""Stand policy may not depend on delivery, storage, OS or SDKs."""

import ast
import importlib
from pathlib import Path


def test_stand_core_dependencies_point_inward():
    base = Path(__file__).resolve().parents[1] / "src/product_search/search"
    forbidden = {"fastapi", "sqlalchemy", "torch", "PIL", "subprocess", "pathlib", "os"}
    for path in base.glob("stand_*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = (
                    [a.name for a in node.names]
                    if isinstance(node, ast.Import)
                    else [node.module or ""]
                )
                assert not any(
                    n.split(".")[0] in forbidden or "infrastructure" in n or ".web" in n
                    for n in names
                ), path.name


def test_composition_roots_import_without_starting_io(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("import started IO")

    import subprocess

    monkeypatch.setattr(subprocess, "Popen", forbidden)
    import sqlalchemy

    monkeypatch.setattr(sqlalchemy, "create_engine", forbidden)
    importlib.import_module("product_search.main")
    importlib.import_module("product_search.infrastructure.stand_worker")
