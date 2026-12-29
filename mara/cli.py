"""
The ``mara`` command: ``mara run target`` and ``mara angel target``
"""

from __future__ import annotations

import asyncio
import importlib
import sys
from pathlib import Path
from types import ModuleType

from . import constants
from .angel import Angel
from .app import Mara
from .exceptions import TargetError


USAGE = """\
Usage: mara run <target>[:name] [arguments]
       mara angel <target>[:name] [arguments]

Run the Mara app in a target script or package with or without the angel. If there
is more than one Mara instance in the target, give the name of the one to run."""


def find_target(target: str) -> Path:
    """
    Get the path of the script or package a target names, ignoring any ``:name``

    Raises ``TargetError`` if there is not one.
    """
    path = Path(target.partition(":")[0]).resolve()
    if (path.is_file() and path.suffix == ".py") or (path / "__init__.py").is_file():
        return path
    script = path.with_name(f"{path.name}.py")
    if script.is_file():
        return script
    raise TargetError(f"Cannot find {target}")


def get_apps(module: ModuleType) -> dict[str, Mara]:
    """
    Get the Mara instances in a module, by name
    """
    return {
        name: value for name, value in vars(module).items() if isinstance(value, Mara)
    }


def load_app(target: str) -> Mara:
    """
    Import a script or package, and get its Mara instance

    The target can end with ``:name`` to pick the instance by name, otherwise there
    must be exactly one. If the script or package has none, but sets ``__mara__`` to
    ``"module"`` or ``"module:name"``, look in that module.

    This runs the code in the script or package, and adds its folder to ``sys.path``.

    Raises ``TargetError`` if it cannot find the instance.
    """
    path = find_target(target)
    name = target.partition(":")[2]
    sys.path.insert(0, str(path.parent))
    module = importlib.import_module(path.name if path.is_dir() else path.stem)
    apps = get_apps(module)

    if (name not in apps if name else not apps) and hasattr(module, "__mara__"):
        module_name, _, reference_name = module.__mara__.partition(":")
        module = importlib.import_module(module_name)
        name = name or reference_name
        apps = get_apps(module)

    if name:
        if name not in apps:
            raise TargetError(f"No Mara instance named {name} in {module.__name__}")
        return apps[name]
    if not apps:
        raise TargetError(f"No Mara instance found in {module.__name__}")
    if len({id(app) for app in apps.values()}) > 1:
        names = ", ".join(apps)
        raise TargetError(f"More than one Mara instance in {module.__name__}: {names}")
    return next(iter(apps.values()))


def main(argv: list[str] | None = None) -> int:
    """
    Run the ``mara`` command, and return its exit code
    """
    args = sys.argv[1:] if argv is None else argv
    if args[:1] in (["-h"], ["--help"]):
        print(USAGE)
        return 0
    if len(args) < 2 or args[0] not in ("run", "angel"):
        print(USAGE)
        return 2

    command, target, *arguments = args
    if command == "angel":
        angel = Angel(
            [sys.executable, "-m", "mara", "run", target, *arguments],
            check=lambda: find_target(target),
        )
        return asyncio.run(angel.run())

    sys.argv = [target, *arguments]
    try:
        app = load_app(target)
    except TargetError as error:
        print(f"mara: {error}", file=sys.stderr)
        return constants.EXIT_TARGET_ERROR
    app.run()
    return 0
