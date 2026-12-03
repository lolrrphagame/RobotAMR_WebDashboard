#!/usr/bin/env bash
set -euo pipefail
project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
python_bin="$project_dir/backend/.venv/bin/python"
if [[ ! -x "$python_bin" ]]; then
  echo 'ERROR: backend/.venv missing. Follow README project-local installation steps.' >&2
  exit 1
fi
cd "$project_dir/backend"
exec env -u PYTHONPATH "$python_bin" -m app.amr_network "$@"
