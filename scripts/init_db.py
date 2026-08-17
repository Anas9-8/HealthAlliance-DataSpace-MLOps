"""Create the application schema without starting the API.

The API creates any missing table at startup, so this script is not needed for the normal
path. It exists because other processes, in particular the Airflow ingestion DAG, write to
that schema and should not have to wait for the API to have run first.

    python scripts/init_db.py
    DATABASE_URL=postgresql://... python scripts/init_db.py
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.db import Base, database_url, get_engine, init_db  # noqa: E402


def main() -> int:
    url = database_url()
    init_db()
    tables = sorted(Base.metadata.tables)
    inspector_tables = sorted(get_engine().dialect.get_table_names(get_engine().connect()))
    print(f"Schema ensured on {url.split('@')[-1]}")
    print(f"  declared: {', '.join(tables)}")
    print(f"  present:  {', '.join(inspector_tables)}")
    missing = [t for t in tables if t not in inspector_tables]
    if missing:
        print(f"  MISSING:  {', '.join(missing)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
