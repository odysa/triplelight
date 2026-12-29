#!/bin/sh
# New study only. Use a new output parent and one invocation per stage.
set -euC
umask 077
test "$#" -eq 2 || { echo 'Usage: sh acquire.sh WORKSPACE freeze|validate|run' >&2; exit 2; }
D=$(cd "$1" && pwd -P)
W="$D/capture"
K="$D/new/driver"
pilot() { python3.12 -IBS -Werror "$K/study.py" "$@"; }
case "$2" in
    freeze)
        test ! -e "$W"
        test "$(cat "$D/stock.tree")" = efe6326c15f76e8a45bd59ea1eea30cc59f6c2ab
        test "$(cat "$D/trial.tree")" = 28bcec0317c1cb82af12556fa1eb2f882fcb1795
        python3.12 -IBS -Werror "$K/tests.py"
        pilot calibrate > "$D/calibration"
        pilot freeze --work "$W" --stock "$D/stock/target/release" --trial "$D/trial/target/release" \
          --patch "$D/new/trial.patch" \
          --patch-sha 3b99edf70e94a16b5e2ae2a5acf14bce77b8e14b9d74d68e42f2d343d1945c44 \
          --trial-tree 28bcec0317c1cb82af12556fa1eb2f882fcb1795 \
          --history "$D/calibration" --history "$D/stock.tree" --history "$D/trial.tree" \
          --history "$D/stock.log" --history "$D/trial.log" --history "$D/new/stock.patch" \
          --bsbm "$D/bsbm" --bi11 "$D/bi11" > "$D/seal"
        cat "$D/seal"
        ;;
    validate|run)
        op=$2
        set -- --work "$W" --seal "$(cat "$D/seal")"
        if test "$op" = validate; then
            out="$D/validation"
            report="$D/preflight"
            bind=--validation
        else
            out="$D/receipt"
            report="$D/report"
            bind=--receipt
            set -- "$@" --validation "$(cat "$D/validation")"
        fi
        rc=0
        pilot "$op" "$@" > "$out" 2> "$D/$op.log" || rc=$?
        if test -s "$out"; then
            cat "$out"
            set -- "$@" "$bind" "$(cat "$out")"
        fi
        grade=0
        pilot report "$@" > "$report" || grade=$?
        printf '%s capture=%s replay=%s\n' "$op" "$rc" "$grade" >&2
        test -s "$out" && test "$rc" = "$grade" || exit 2
        exit "$grade"
        ;;
    *) echo 'Expected freeze, validate or run.' >&2; exit 2;;
esac
