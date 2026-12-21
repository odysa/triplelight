run_wdbench_delegated() {
    sudo systemd-run --quiet --wait --collect --pipe \
        --uid="$(id -u)" --gid="$(id -g)" --working-directory="$PWD" \
        --setenv=TMPDIR="${TMPDIR:-/tmp}" --setenv=RAYON_NUM_THREADS="${RAYON_NUM_THREADS:-2}" \
        --unit="tl-wd-$$-$RANDOM" -p Delegate=yes -p OOMPolicy=continue \
        /bin/bash -eu -s -- "$@" <<'UNIT'
group=$(awk -F: '$1 == "0" {print $3}' /proc/self/cgroup)
case "$group" in /system.slice/tl-wd-*.service) ;; *) exit 1 ;; esac
parent="/sys/fs/cgroup$group"
mkdir "$parent/driver"
printf '%s\n' "$$" > "$parent/driver/cgroup.procs"
printf '+memory\n' > "$parent/cgroup.subtree_control"
if grep -qw io "$parent/cgroup.controllers"; then
    printf '+io\n' > "$parent/cgroup.subtree_control"
fi
if [ "$1" = check ]; then
    export WDBENCH_CGROUP_PARENT="$parent" WDBENCH_HTTP="$2" WDBENCH_IDS="$3"
    exec python3 -m unittest discover -s bench/vldb/wdbench -p test_cgroup.py -v
fi
exec python3 bench/vldb/wdbench/run.py --cgroup-parent "$parent" "$@"
UNIT
}

run_wdbench_delegated "$@"
