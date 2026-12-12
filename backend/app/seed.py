"""Load demo data: marketplace accounts/vendors/products + the first comparator refresh.

    uv run alembic upgrade head
    uv run python -m app.seed

Safe to run twice: both seeders skip what already exists.
"""

from app.db import SessionLocal
from app.seed_comparator import seed_comparator
from app.seed_marketplace import seed_marketplace


def main() -> None:
    with SessionLocal() as db:
        seed_marketplace(db)
        print("marketplace seed: ok")
        seed_comparator(db)
        print("comparator seed: ok")


if __name__ == "__main__":
    main()
