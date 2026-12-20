#!/usr/bin/env bash
# Create one transient delegated subtree. Run the driver as the invoking user.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd -P)
threads=${RAYON_NUM_THREADS:-4}
[[ $threads =~ ^[1-9][0-9]*$ && -e /sys/fs/cgroup/cgroup.controllers ]]
prefix=()
if (( EUID != 0 )); then prefix=(sudo); fi
"${prefix[@]}" systemd-run --quiet --wait --collect --pipe \
    --uid="$(id -u)" --gid="$(id -g)" --working-directory="$PWD" \
    --setenv=TMPDIR="${TMPDIR:-/tmp}" --setenv=RAYON_NUM_THREADS="$threads" \
    --unit="tl-blocks-$$-$RANDOM" -p Delegate=yes -p OOMPolicy=continue \
    /bin/bash -eu -s -- "$here" "$@" <<'UNIT'
umask 077
group=$(awk -F: '$1 == "0" {print $3}' /proc/self/cgroup)
case "$group" in /system.slice/tl-blocks-*.service) ;; *) exit 1 ;; esac
parent="/sys/fs/cgroup$group"
mkdir "$parent/driver"
printf '%s\n' "$$" > "$parent/driver/cgroup.procs"
printf '+memory\n' > "$parent/cgroup.subtree_control"
if grep -qw io "$parent/cgroup.controllers"; then
    printf '+io\n' > "$parent/cgroup.subtree_control"
fi
driver=$1/blocks.py
shift
exec python3 -B "$driver" "$@" --parent "$parent"
UNIT
