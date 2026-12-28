#!/bin/sh
set -eu
export TEMPORAL_ADDRESS="$(hostname -i | awk '{print $1}'):7233"
bash /etc/temporal/auto-setup.sh
exec /etc/temporal/entrypoint.sh
