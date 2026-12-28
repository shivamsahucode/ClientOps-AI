#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
python3 manage.py upgrade --release "${1:?Provide a new release tag}"
