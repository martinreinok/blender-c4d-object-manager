"""Import the add-on from this repository as the package ``c4d_object_manager``."""
import importlib.util
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_addon():
    if "c4d_object_manager" in sys.modules:
        return sys.modules["c4d_object_manager"]
    spec = importlib.util.spec_from_file_location(
        "c4d_object_manager", os.path.join(REPO_ROOT, "__init__.py"),
        submodule_search_locations=[REPO_ROOT])
    module = importlib.util.module_from_spec(spec)
    sys.modules["c4d_object_manager"] = module
    spec.loader.exec_module(module)
    return module
