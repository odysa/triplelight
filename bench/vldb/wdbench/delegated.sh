#!/bin/bash
# Wrap an individual WDBench command in an unprivileged transient service.
# Use only inside a dedicated benchmark checkout and local data directory.
set -euo pipefail
: "${TMPDIR:?set TMPDIR to a dedicated benchmark scratch directory}"
cd "$(dirname "$0")/../../.."
if [[ "${1:-}" != --inside ]]; then
    exec systemd-run --user --quiet --wait --collect --pipe \
        --unit="tl-wd-$BASHPID-$RANDOM" --working-directory="$PWD" \
        --setenv=TMPDIR="$TMPDIR" --setenv=RAYON_NUM_THREADS="${RAYON_NUM_THREADS:-4}" \
        -p Delegate=yes -p OOMPolicy=continue -p MemoryMax=13G -p MemorySwapMax=0 \
        /bin/bash bench/vldb/wdbench/delegated.sh --inside "$@"
fi
shift
group=$(awk -F: '$1 == "0" {print $3}' /proc/self/cgroup)
case "$group" in /user.slice/*/tl-wd-*.service) ;; *) exit 1 ;; esac
parent="/sys/fs/cgroup$group"
mkdir "$parent/driver"
printf '%s\n' "$$" > "$parent/driver/cgroup.procs"
printf '+memory\n' > "$parent/cgroup.subtree_control"
if grep -qw io "$parent/cgroup.controllers"; then
    printf '+io\n' > "$parent/cgroup.subtree_control"
fi
if [[ "$1" = check ]]; then
    export WDBENCH_CGROUP_PARENT="$parent" WDBENCH_HTTP="$2" WDBENCH_IDS="$3"
    exec python3 -B -m unittest discover -s bench/vldb/wdbench -p test_cgroup.py -v
fi
case "$1" in
    expanded) shift; program=expanded_run.py ;;
    subset) shift; program=paired_subset.py ;;
    guards) shift; program=paired_guards.py ;;
    thermal) shift; program=paired_thermal.py ;;
    *) program=run.py ;;
esac
exec python3 -B "bench/vldb/wdbench/$program" --cgroup-parent "$parent" "$@"
