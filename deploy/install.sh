#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
for tool in python3 docker openssl; do command -v "$tool" >/dev/null; done
docker compose version
docker info >/dev/null
python3 -c 'import sys, cryptography; assert sys.version_info >= (3,10)'
if [[ ! -f state/env ]]; then
  python3 configure.py "$@"
elif (( $# )); then
  echo "Already configured. Refusing to overwrite deployment state." >&2
  exit 1
fi
python3 manage.py install
