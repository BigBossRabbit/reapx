#!/usr/bin/env python3
"""reapx_paths.py — the data-dir seam (the one-tree, two-shapes contract).

Everything the engine writes (saved_items.json, mapped_items.json,
new_items.json, categorized_items.json, opportunities.json, ledger.json) lives
under :func:`resolve_data_dir`, resolved in this order:

  1. an explicit ``--data-dir <path>`` argument (what the plugin layer passes
     — the host-owned ``plugin_data_dir("reapx")``: outside the install
     tree, survives ``hermes plugins update``/``remove``, follows the active
     profile);
  2. the ``REAPX_DATA_DIR`` environment variable (a standalone
     debugging affordance; never required);
  3. the standalone default ``<repo>/data``.

This module must never import another engine script (it is imported first by
everything else). It is the ONLY place the engine learns about a data root.
"""
from __future__ import annotations

import os
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent

# The standalone default (repo-relative).
DEFAULT_DATA_DIR = SCRIPT_DIR.parent / "data"

# The data-dir flag every seam-enabled script declares (see add_data_dir_arg).
DATA_DIR_FLAG = "--data-dir"

ENV_VAR = "REAPX_DATA_DIR"


def resolve_data_dir(data_dir=None) -> Path:
    """Resolve the engine's data root: explicit arg > env var > ``<repo>/data``."""
    if data_dir:
        return Path(data_dir).expanduser()
    env = os.environ.get(ENV_VAR)
    if env:
        return Path(env).expanduser()
    return DEFAULT_DATA_DIR


def data_file(name, data_dir=None) -> Path:
    """``resolve_data_dir(data_dir) / name`` — the one way engine scripts name a
    data file (callers must not build their own data paths)."""
    return resolve_data_dir(data_dir) / name


def add_data_dir_arg(parser) -> None:
    """Declare ``--data-dir`` on a script's argument parser."""
    parser.add_argument(
        DATA_DIR_FLAG, default=None,
        help="engine data directory (default: the repo's data/; the plugin "
             "layer passes its plugin-data dir)")


def strip_data_dir_flag(argv) -> list:
    """Drop a leading ``--data-dir <path>`` pair from *argv*."""
    out = list(argv or [])
    if DATA_DIR_FLAG in out:
        i = out.index(DATA_DIR_FLAG)
        del out[i:i + 2]
    return out


if __name__ == "__main__":  # tiny self-test (no engine imports)
    import sys

    here = resolve_data_dir()
    ok = here == DEFAULT_DATA_DIR
    print(f"default data dir : {here} {'OK' if ok else 'MISMATCH'}")
    os.environ[ENV_VAR] = "/tmp/reapx-env-probe"
    ok = str(resolve_data_dir()) == "/tmp/reapx-env-probe"
    print(f"env override    : {resolve_data_dir()} {'OK' if ok else 'MISMATCH'}")
    ok = str(resolve_data_dir("/tmp/reapx-explicit")) == "/tmp/reapx-explicit"
    print(f"explicit arg    : {resolve_data_dir('/tmp/reapx-explicit')} "
          f"{'OK' if ok else 'MISMATCH'}")
    del os.environ[ENV_VAR]
    sys.exit(0 if ok else 1)
