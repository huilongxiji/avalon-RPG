"""独立后端入口：uv run app.py；开发重载 uv run app.py --reload。"""

from avalon_server.interfaces.cli.main import main

if __name__ == "__main__":
    raise SystemExit(main())
