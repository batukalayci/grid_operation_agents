#!/usr/bin/env bash
# gridfans demo launcher — starts the Streamlit click-and-watch app.
#
#   ./run.sh
#
# On first run it installs dependencies; after that it just launches the app at
# http://localhost:8501. Press Ctrl+C to stop.

set -e
cd "$(dirname "$0")"

# Use a local virtualenv if one exists (created with: python -m venv .venv).
if [ -d ".venv" ]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi

# Install dependencies on first run only (skipped once streamlit is importable).
if ! python -c "import streamlit" >/dev/null 2>&1; then
  echo "First run — installing dependencies (this can take a minute)…"
  python -m pip install -q -r requirements.txt
fi

# Heads-up about which mode will run.
if python -c "import os,sys; sys.exit(0 if os.environ.get('ANTHROPIC_API_KEY') else 1)" 2>/dev/null \
   || { [ -f .env ] && grep -q '^ANTHROPIC_API_KEY=..' .env; }; then
  echo "ANTHROPIC_API_KEY detected → the Claude agent is available in the UI."
else
  echo "No ANTHROPIC_API_KEY → the rule-based policy will run (still a full demo)."
fi

echo "Launching gridfans demo → http://localhost:8501   (Ctrl+C to stop)"
exec streamlit run app.py
