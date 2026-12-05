"""src.db.queries is a package of modules by subject (split from one module, no change in behaviour).

Each owning module is reachable by its dotted name, and every legacy name, the valuation function
included, still imports from the package (Codex #91 C1: a module named like a legacy function was
masked by it).
"""
import importlib
import pkgutil
import types

import src.db.queries as queries


def test_every_owning_module_is_its_package_attribute():
    names = [m.name for m in pkgutil.iter_modules(queries.__path__)]
    assert len(names) == 5
    for name in names:
        module = importlib.import_module(f"src.db.queries.{name}")
        assert getattr(queries, name) is module, name
        assert isinstance(module, types.ModuleType)


def test_the_legacy_valuation_function_still_imports_from_the_package():
    from src.db.queries import valuation, valuation_sql
    assert callable(valuation) and not isinstance(valuation, types.ModuleType)
    assert valuation.__module__ == valuation_sql.__module__
