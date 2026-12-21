#!/usr/bin/env bash
# Run each revision from a fresh checkout with independent binary directories.
# Usage: bash run.sh CASE main-bin candidate-bin candidate-checkout fresh-path [legacy-bin]
set -euo pipefail
umask 077
main=crj5
case "$1" in
    v5) candidate=mix1;;
    joint) candidate=mix6;;
    bgp) candidate=mix7;;
    probes) candidate=mix8;;
    skew|confirm) main=crj6; candidate=mix12;;
    multi) main=crj6; candidate=mix15; legacy=$(realpath "$6");;
    *) exit 1;;
esac
t=$1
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
if [[ $t == multi ]];then
    mkdir -p mix12/examples
    cp "$legacy/triplelight" mix12/
    cp "$legacy/examples/embedded_bench" mix12/examples/
fi
cp -R "$tree/bench" .
a=$PWD/$main
b=$PWD/$candidate
export RAYON_NUM_THREADS=4 PYTHONDONTWRITEBYTECODE=1
unset TL_PACKED_SEARCH TL_PACKED_FETCH TL_FAST_V5 TL_PACKED_ORDER TL_PACKED_MULTI TL_PACKED_BORROW TL_SHARED_POS TL_ADAPTIVE TL_POS_READS_PER_K TL_PACKED_TAIL TL_PACKED_BGP TL_PACKED_TRACE TL_PACKED_FILTER TL_PACKED_LAYOUT TL_PACKED_SOURCE BENCH_CACHE_MIB TRIPLELIGHT_TRACE_PLAN TRIPLELIGHT_HOST TL_CRJ TL_CRJ_LOG TL_CRJ_FACTOR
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
    if [[ -e bench/vldb/packed_report.py ]];then
        step "$tag-report" python3 -B bench/vldb/packed_report.py "$out/$tag.json" "$out/$tag.vs-off.json" || return 1
        if [[ " $* " == *" --baseline "* ]];then
            step "$tag-main" python3 -B bench/vldb/packed_report.py "$out/$tag.json" "$out/$tag.vs-main.json" --control main || return 1
        fi
    fi
}
run(){
    local pos format codec src f
    if [[ "$t" == probes || "$t" == skew || "$t" == multi ]];then
        step prepare python3 -B "$h" prepare "$q" --items 262144 --needles || return 1
    else
        step prepare python3 -B "$h" prepare "$q" --items 131072 || return 1
    fi
    sha256sum fixture/input.nt > "$out/source"
    build v5 "$a" plain plain || return 1
    case "$t" in
    v5)
        trial v5-core v5 --baseline "$a" --layouts adaptive --arms off decoded stream reuse full || return 1
        trial v5-layout v5 --layouts dense sparse adaptive --arms off stream full || return 1
        trial v5-fresh v5 --baseline "$a" --layouts adaptive --arms off stream full --isolated --only 01-dense 03-strided 16-sparse-pair 17-mixed 19-skew-sparse || return 1
        ;;
    confirm)
        trial core v5 --baseline "$a" --layouts adaptive --arms off decoded stream reuse full || echo "review core"
        trial layout v5 --layouts dense sparse adaptive --arms off stream full || echo "review layout"
        trial seed v5 --baseline "$a" --seed packed --layouts adaptive --arms off stream full || echo "review seed"
        trial isolated v5 --baseline "$a" --layouts adaptive --arms off stream full --isolated --only 01-dense 03-strided 16-sparse-pair 17-mixed 19-skew-sparse || echo "review fresh"
        if build both "$b" all share;then
            for src in plain osp gap all;do
                TL_PACKED_SOURCE="$src" trial "both-$src" both --layouts adaptive --arms off stream full --only 01-dense 03-strided 05-three 16-sparse-pair 17-mixed 19-skew-sparse || echo "review $src"
            done
        fi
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
    bgp)
        trial v5-seed v5 --baseline "$a" --seed packed --layouts adaptive --arms off decoded stream full || echo "review seed"
        if build both "$b" all share;then
          TL_PACKED_SOURCE=all trial both-seed both --seed adaptive --layouts adaptive --arms off stream full || echo "review both-seed"
        fi
        ;;
    multi)
        local saved="$b" m
        b="$PWD/mix12"
        sha256sum "$b"/{triplelight,examples/embedded_bench} >>"$out/bins"
        trial legacy v5 --baseline "$a" --layouts adaptive --multi off --arms off decoded stream full || echo "review legacy"
        b="$saved"
        for m in off window feedback adaptive;do
            trial "multi-$m" v5 --baseline "$a" --layouts adaptive --multi "$m" --arms off decoded stream full || echo "review multi-$m"
        done
        for m in off feedback adaptive;do
            trial "prime-$m" v5 --baseline "$a" --layouts adaptive --multi "$m" --prime --arms off stream reuse full || echo "review prime-$m"
        done
        trial first v5 --baseline "$a" --layouts adaptive --multi adaptive --arms off stream full --isolated --only 25-cluster 26-scatter 31-reorder 32-late-empty 35-emit || echo "review multi-first"
        ;;
    probes|skew)
        for f in sweep fence target adaptive;do
            trial "probes-$f" v5 --layouts adaptive --arms off decoded stream full --filter "$f" --only 03-strided 13-sparse 14-skew 15-tiny 20-scattered 21-clustered 22-half 23-reverse 24-misses || echo "review $f"
        done
        if [[ "$t" == skew ]];then
            trial fresh v5 --isolated --layouts adaptive --arms off stream full --filter adaptive --only 20-scattered 21-clustered 22-half 24-misses || echo "review skew fresh"
            return 0
        fi
        for f in fence adaptive;do
           step "first-$f" python3 -B "$h" bench "$q" "$PWD/stores/v5" "$out/first-$f.json" --release "$b" --modes ids --layouts adaptive --arms off stream full --filter "$f" --runs 7 --passes 4 --isolated --diagnostics --only 13-sparse 14-skew 20-scattered 21-clustered 22-half 23-reverse 24-misses || echo "review first-$f"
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
