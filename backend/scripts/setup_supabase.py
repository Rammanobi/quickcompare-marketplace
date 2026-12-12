"""Create the schema and demo data in the Supabase database.

Run from backend/:   uv run python scripts/setup_supabase.py

It asks for your project ref and region (Supabase > Connect > Session pooler) and the
database password (hidden input), percent-encodes the password, runs `alembic upgrade head`
and the seed against Supabase, and gives you the DATABASE_URL for the GitHub secret and the
API host. Nothing is written to disk.
"""

import getpass
import os
import subprocess
import sys
import urllib.parse

PORT = 5432  # Session pooler (IPv4)
DB = "postgres"


def main() -> int:
    ref = input("Supabase project ref (the id in your project URL): ").strip()
    region = input("Region [ap-south-1]: ").strip() or "ap-south-1"
    if not ref:
        print("No project ref given, nothing done.")
        return 1
    host, user = f"aws-0-{region}.pooler.supabase.com", f"postgres.{ref}"
    password = getpass.getpass("Supabase database password (input hidden): ")
    if not password:
        print("No password given, nothing done.")
        return 1
    url = (f"postgresql+psycopg://{user}:{urllib.parse.quote(password, safe='')}"
           f"@{host}:{PORT}/{DB}?sslmode=require")
    env = {**os.environ, "DATABASE_URL": url, "APP_ENV": "production"}

    for step, cmd in [("Creating tables", ["alembic", "upgrade", "head"]),
                      ("Loading demo data", [sys.executable, "-m", "app.seed"])]:
        print(f"\n== {step} ==")
        if subprocess.run(cmd, env=env).returncode != 0:
            print(f"{step} failed. Check the password and that the project is Healthy.")
            return 1

    print("\nDone: tables created and demo data loaded in Supabase.")
    if sys.platform == "win32":
        # Copy to the clipboard instead of printing, so the password never shows on screen.
        subprocess.run(["clip"], input=url.encode("utf-16-le"), check=False)
        print("The full DATABASE_URL is now on your clipboard.")
        print("Paste it into GitHub > Settings > Secrets and variables > Actions > "
              "New repository secret, name: DATABASE_URL")
    else:
        if input("Print the DATABASE_URL to copy? [y/N] ").strip().lower() == "y":
            print(url)
    return 0


if __name__ == "__main__":
    sys.exit(main())
