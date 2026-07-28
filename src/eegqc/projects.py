"""Loading a project's ``config.py``.

A project is just a directory containing a ``config.py`` that defines a
``DATASET`` (a :class:`eegqc.dataset.Dataset`). Keeping it a plain module means a
project directory can also hold its own scripts, its data symlink and its
reports, without becoming an installable package.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

CONFIG_NAME = "config.py"
DATASET_ATTR = "DATASET"


def load_dataset(project, attr=DATASET_ATTR):
    """Import ``<project>/config.py`` and return its ``DATASET``.

    ``project`` may be the directory or the ``config.py`` itself. Raises
    ``FileNotFoundError`` if there is no config, ``AttributeError`` if it defines
    no dataset.
    """
    path = Path(project)
    if path.is_dir():
        path = path / CONFIG_NAME
    if not path.is_file():
        raise FileNotFoundError(
            f"no {CONFIG_NAME} in {Path(project)} -- a project directory must "
            f"contain one defining {attr}"
        )

    spec = importlib.util.spec_from_file_location(
        f"eegqc_project_{path.parent.name}", path
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    if not hasattr(module, attr):
        raise AttributeError(f"{path} defines no {attr}")
    return getattr(module, attr)


def discover(root="projects") -> dict[str, Path]:
    """Project name -> directory, for every subdirectory holding a config.py."""
    root = Path(root)
    if not root.is_dir():
        return {}
    return {p.name: p for p in sorted(root.iterdir())
            if (p / CONFIG_NAME).is_file()}
