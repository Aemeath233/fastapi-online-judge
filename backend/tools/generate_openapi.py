"""Generate and verify the OpenAPI document without starting the app or any service."""

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / "docs" / "openapi.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT / "backend"))
    os.environ.update(APP_ENV="test", EMAIL_ACCOUNTS_ENABLED="false", EMAIL_CODE_SECRET="")

    from app.main import app

    # Do not enter application lifespan; this reads route metadata only.
    schema = app.openapi()
    if args.check:
        if schema != json.loads(TARGET.read_text(encoding="utf-8")):
            raise SystemExit("OpenAPI is stale. Regenerate the document, then run pnpm gen:api.")
        print("OpenAPI matches the application.")
    else:
        text = json.dumps(schema, ensure_ascii=False, indent=2) + "\n"
        TARGET.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
