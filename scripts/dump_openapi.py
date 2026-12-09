"""Write docs/openapi.json from the live application object.

Usage:  python -m scripts.dump_openapi
        python scripts/dump_openapi.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

NEWLINE = chr(10)


def main() -> int:
    settings = Settings(database_url="postgresql+psycopg://unused@127.0.0.1:1/unused")
    application = create_app(settings=settings)
    spec = application.openapi()
    out = ROOT / "docs" / "openapi.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + NEWLINE, encoding="utf-8")
    paths = sorted(spec.get("paths", {}))
    print("wrote " + out.relative_to(ROOT).as_posix())
    print("paths: " + str(len(paths)))
    for path in paths:
        methods = sorted(method.upper() for method in spec["paths"][path])
        print("  " + ", ".join(methods) + " " + path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
