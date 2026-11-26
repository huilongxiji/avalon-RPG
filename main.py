"""Root orchestration entry: uv run main.py (detached supervisor by default)."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.pycache_prefix = str(ROOT / "data/cache/python")
os.environ["PYTHONPYCACHEPREFIX"] = sys.pycache_prefix
sys.dont_write_bytecode = True

from launcher.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(ROOT))
