#!/usr/bin/env bash
# One delegated cgroup per native server. Docker creates its own leaf.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd -P)
[[ -e /sys/fs/cgroup/cgroup.controllers && -S /var/run/docker.sock ]]
docker --host unix:///var/run/docker.sock version --format '{{.Server.Version}}' >&2
prefix=()
if (( EUID != 0 )); then prefix=(sudo -n); fi
"${prefix[@]}" systemd-run --quiet --wait --collect --pipe \
    --uid="$(id -u)" --gid="$(id -g)" --working-directory="$PWD" \
    --setenv=TMPDIR="${TMPDIR:-/tmp}" --setenv=RAYON_NUM_THREADS=4 \
    --unit="tl-peers-$$-$RANDOM" -p Delegate=yes -p OOMPolicy=continue \
    /bin/bash -eu -s -- "$here/peers_run.py" "$@" <<'UNIT'
umask 077
group=$(awk -F: '$1 == "0" {print $3}' /proc/self/cgroup)
case "$group" in /system.slice/tl-peers-*.service) ;; *) exit 1 ;; esac
parent="/sys/fs/cgroup$group"
mkdir "$parent/driver"
printf '%s\n' "$$" > "$parent/driver/cgroup.procs"
printf '+memory\n' > "$parent/cgroup.subtree_control"
if grep -qw io "$parent/cgroup.controllers"; then
    printf '+io\n' > "$parent/cgroup.subtree_control"
fi
exec python3 -B "$@" --parent "$parent"
UNIT
