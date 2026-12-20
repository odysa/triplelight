#!/usr/bin/env bash
# Run each revision from a fresh checkout with independent binary directories.
# Usage: bash run.sh v5|joint main-bin candidate-bin candidate-checkout fresh-path
set -euo pipefail
umask 077
case "$1" in
    v5) candidate=mix1;;
    joint) candidate=mix6;;
    *) exit 1;;
esac
t=$1
main=crj5
control=$(realpath "$2")
build=$(realpath "$3")
tree=$(realpath "$4")
mkdir "$5"
cd "$5"
mkdir -p "$main/examples" "$candidate/examples" results stores
cp "$control/triplelight" "$main/"
cp "$control/examples/embedded_bench" "$main/examples/"
cp "$build/triplelight" "$candidate/"
cp "$build/examples/embedded_bench" "$candidate/examples/"
cp -R "$tree/bench" .
a=$PWD/$main
b=$PWD/$candidate
export RAYON_NUM_THREADS=4 PYTHONDONTWRITEBYTECODE=1
unset TL_PACKED_ORDER TL_PACKED_MULTI TL_PACKED_BORROW TL_SHARED_POS TL_ADAPTIVE TL_POS_READS_PER_K TL_PACKED_TAIL TL_PACKED_BGP TL_PACKED_TRACE TL_PACKED_FILTER TL_PACKED_LAYOUT TL_PACKED_SOURCE BENCH_CACHE_MIB TRIPLELIGHT_TRACE_PLAN TRIPLELIGHT_HOST TL_CRJ TL_CRJ_LOG TL_CRJ_FACTOR
out=$PWD/results
h=bench/vldb/packed_tail.py
q=$PWD/fixture
cat /proc/sys/kernel/random/boot_id > "$out/boot"
sha256sum "$a"/{triplelight,examples/embedded_bench} "$b"/{triplelight,examples/embedded_bench} >"$out/bins"
printf 'main=%s candidate=%s case=%s threads=%s\n' "$main" "$candidate" "$t" "$RAYON_NUM_THREADS" > "$out/case"
uname -r >>"$out/case"
df -h .
step(){
    local name=$1;shift
    cmp "$out/boot" /proc/sys/kernel/random/boot_id
    echo "$name $(date -u)"
    if /usr/bin/time -v -o "$out/$name.resources" "$@" >"$out/$name.log" 2>&1;then
        printf '%s ok\n' "$name" >> "$out/status"
    else
        local rc=$?
        printf '%s failed-%s\n' "$name" "$rc" >> "$out/status"
        tail -5 "$out/$name.log"
        return 1
    fi
    cmp "$out/boot" /proc/sys/kernel/random/boot_id
}
build(){
    local format="$1" binary="$2" codec="$3" pos="$4"
    step "$format-ingest" env TL_SHARED_POS="$pos" TL_ADAPTIVE="$codec" "$binary/triplelight" build-disk "$q/input.nt" "$PWD/stores/$format" --build-external || return 1
    step "$format-verify" "$binary/triplelight" verify "$PWD/stores/$format" || return 1
    stat -c '%n %s %b' "stores/$format"/* >"$out/$format.files"
    sha256sum "stores/$format"/* >"$out/$format.sha256"
    if [[ $format != v5 ]];then
       step "$format-check" python3 -B bench/vldb/verify_frames.py "$PWD/stores/v5" "$PWD/stores/$format" || return 1
    fi
}
trial(){
    local tag="$1" format="$2";shift 2
    step "$tag" python3 -B "$h" bench "$q" "$PWD/stores/$format" "$out/$tag.json" --release "$b" --modes http owned ids --runs 7 --passes 2 --diagnostics "$@" || return 1
    sha256sum -c "$out/$format.sha256" > /dev/null || { echo "$tag failed-mutation" >> "$out/status"; return 1; }
}
run(){
    local pos format codec src
    step prepare python3 -B "$h" prepare "$q" --items 131072 || return 1
    sha256sum fixture/input.nt > "$out/source"
    build v5 "$a" plain plain || return 1
    case "$t" in
    v5)
        trial v5-core v5 --baseline "$a" --layouts adaptive --arms off decoded stream reuse full || return 1
        trial v5-layout v5 --layouts dense sparse adaptive --arms off stream full || return 1
        trial v5-fresh v5 --baseline "$a" --layouts adaptive --arms off stream full --isolated --only 01-dense 03-strided 16-sparse-pair 17-mixed 19-skew-sparse || return 1
        ;;
    joint)
        trial v5-core v5 --baseline "$a" --layouts adaptive --arms off decoded stream reuse full || return 1
        for format in shared gap both filter balance;do
            case $format in
               shared) pos=share;codec=plain;;
               gap) pos=plain;codec=gap;;
               both) pos=share;codec=all;;
               filter) pos=filter;codec=all;;
               balance) pos=balance;codec=all;;
            esac
            build "$format" "$b" "$codec" "$pos" || continue
            trial "$format-core" "$format" --layouts adaptive --arms off decoded stream full || echo "review $format-core"
            case $format in
              both|balance)
                 for src in plain osp gap all;do
                   TL_PACKED_SOURCE="$src" trial "$format-source-$src" "$format" --layouts adaptive --arms off stream full --only 01-dense 03-strided 05-three 16-sparse-pair 17-mixed 19-skew-sparse || echo "review $format/$src"
                 done
                 ;;
            esac
        done
        ;;
    *) return 1;;
    esac
}
run || echo incomplete >>"$out/status"
cmp "$out/boot" /proc/sys/kernel/random/boot_id
sha256sum -c "$out/bins"
sha256sum -c "$out/source"
(cd results;sha256sum * >CHECKSUMS)

cat "$out/status"
! grep -Eq "failed|incomplete" "$out/status"
