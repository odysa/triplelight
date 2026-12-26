#!/usr/bin/env bash
# Verify the complete W1 schedule using only the committed inputs and reference evidence.
set -euo pipefail
cd "$(dirname "$0")/../../.."
export PYTHONPATH="$PWD:$PWD/bench/vldb/wdbench"
d=bench/results/wd-linux-full-01
runs=("$d"/{A-ids,P-ids,P-http,A-http}.json.gz)
lock=acf975ecd66ded172658fc488fd89b431630030f9f056112fe9ba6454e256930
paired=d599d6ee45a534d51da1457e09e7686dbc78eb2479b8c23ff87f6897595185b2
# Each checker reopens and validates the archives. The roster also binds the
# archive, binary, manifest, receipt, coverage, samples and cgroup digests.
verify_report() {
    local view="$1" hash="$2"
    shift 2
    python3 -B -m "bench.vldb.wdbench.gap_$view" "${runs[@]}" \
        --check "$d/$view.json" --sha256 "$hash" "$@"
}
verify_report compare "$paired" --timing
locked=(--roster "$d/roster.json" --roster-sha256 "$lock")
verify_report four faef4e2566606dc72b2a602500e3c62c2dee30a119fd501330d02a758602064d \
    "${locked[@]}" --paired-sha256 "$paired"
verify_report shapes 5cc3899de560d4d36b77f97d775f8eb53f78dc7d37e49007378e228521090a1b "${locked[@]}"
verify_report regrade 180449406c161588320fe4a131e806e0baba19fe77311b2a5c29e34215390c85 "${locked[@]}"
python3 -B -m bench.vldb.wdbench.paired_cases --verify-ids-tail-packs "${runs[0]}" "${runs[1]}" |
    cmp - "$d/ids-tail.json"
