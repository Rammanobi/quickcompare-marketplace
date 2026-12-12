#!/usr/bin/env bash
# Pre-push safety check: run from the repo root before every push.
#   bash scripts/check_secrets.sh
# Fails if any file that git would commit is a secret file, or contains something
# that looks like a real credential. .env.example files and placeholders are allowed.
set -u
cd "$(git rev-parse --show-toplevel)" || exit 2
fail=0

files=$(git ls-files --cached --others --exclude-standard)

echo "1) Secret-looking file names that git would include:"
bad_names=$(echo "$files" | grep -Ei '(^|/)\.env($|\.)|\.pem$|\.key$|id_rsa|credentials|\.pdf$|(^|/)(env|venv|\.venv)/' \
  | grep -v '\.env\.example$')
if [ -n "$bad_names" ]; then echo "$bad_names"; fail=1; else echo "   none"; fi

echo "2) Credential patterns inside files git would include:"
patterns='postgres(ql)?(\+psycopg)?://[^:@/ ]+:[^@[ <]{6,}@|sk-ant-[A-Za-z0-9_-]{10,}|sk-[A-Za-z0-9]{32,}|ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|AKIA[0-9A-Z]{16}|eyJ[A-Za-z0-9_-]{20,}\.eyJ[A-Za-z0-9_-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY'
# Local docker dev URL qc:qc and placeholders are allowed.
hits=$(echo "$files" | grep -vE '(package-lock\.json|uv\.lock)$' \
  | xargs -d '\n' grep -nIE "$patterns" 2>/dev/null \
  | grep -vE 'qc:qc@|<password>|<encoded-password>|\[YOUR-|CHANGE_ME|change-me')
if [ -n "$hits" ]; then echo "$hits"; fail=1; else echo "   none"; fi

if [ $fail -ne 0 ]; then echo "SECRET CHECK FAILED: fix the items above before pushing."; exit 1; fi
echo "Secret check passed."
