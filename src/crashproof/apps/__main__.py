"""Start the agent, or carry on if it was running: python -m crashproof.apps NAME RUN FOLDER"""

import importlib
import importlib.util
import sys
from pathlib import Path

from ..kill import watch_sqlite


def load(name: str):
    """One of the agents here, or a .py file with a `main(run, folder, setting)`."""
    if name.endswith(".py"):
        spec = importlib.util.spec_from_file_location("agent_under_test", name)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module, ""
    module, _, setting = name.partition(".")
    return importlib.import_module(f"crashproof.apps.{module}"), setting


if __name__ == "__main__":
    name, run, folder = sys.argv[1:4]
    watch_sqlite()  # before the framework is imported
    app, setting = load(name)
    print("ANSWER", app.main(run, Path(folder), setting), flush=True)
