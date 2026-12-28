#!/usr/bin/env bash
# Regenerate from the packet only, leaving the checkout clean.
set -euo pipefail
cd "$(dirname "$0")"
py="${PYTHON:-python3}"
"$py" -IBS -Werror -c 'import sys; assert sys.version_info >= (3,12)'
tmp="$(mktemp -d "${TMPDIR:-/tmp}/dependency-replay.XXXXXXXX")"
tmp="$(cd "$tmp" && pwd -P)"
trap 'rm -rf -- "$tmp"' EXIT

check_manifest() {
  if command -v sha256sum >/dev/null; then
    sha256sum -c "$1"
  else
    shasum -a 256 -c "$1"
  fi
}
run_reference() {
  "$py" -IBS -Werror "$@"
}

check_manifest SHA256SUMS
for p in generator first spelling methods stock sensitivity order order/pricing order/uncertainty; do
  (cd "$p" && check_manifest SHA256SUMS >/dev/null)
done
(
  cd generator
  run_reference kit.py generate "$tmp/items"
  run_reference kit.py verify "$tmp/items"
  run_reference test.py "$tmp/items"
  (cd "$tmp/items" && check_manifest "$OLDPWD/REGENERATED.sha256" >/dev/null)
)
(
  cd methods
  run_reference test.py
  run_reference prepare.py generate "$tmp/work"
  run_reference prepare.py verify "$tmp/work"
)
(cd first && run_reference replay.py --workload ../generator --self-test --output "$tmp/first")
(cd spelling && run_reference replay.py --siblings .. --self-test --output "$tmp/spelling")
(
  cd repeat
  check_manifest SHA256SUMS >/dev/null
  cp -R spelling "$tmp/again-spelling"
  gzip -dc spelling/calls.tsv.gz > "$tmp/again-spelling/calls.tsv"
  run_reference ../first/replay.py --workload ../generator --rerun first --output "$tmp/first-repeat"
  run_reference ../spelling/replay.py --siblings .. --rerun "$tmp/again-spelling" --output "$tmp/spelling-repeat"
  cmp primary.tsv "$tmp/first-repeat/primary.tsv"
  cmp gates.tsv "$tmp/spelling-repeat/gates.tsv"
  cmp first-throughput.tsv "$tmp/first-repeat/throughput.tsv"
  cmp spelling-throughput.tsv "$tmp/spelling-repeat/throughput.tsv"
)
(cd sensitivity && run_reference replay.py --self-test)
(cd stock && run_reference replay.py && run_reference test.py)
(cd order && run_reference verify.py)
(cd order/uncertainty && run_reference verify.py | cmp - expected.json)
(
  cd order/pricing
  run_reference test.py | cmp - expected.json
  run_reference history.py "$tmp/items/data" ../../spelling/diagnostics.tsv "$tmp/history"
  run_reference reuse.py "$tmp/items/data" ../../spelling/diagnostics.tsv "$tmp/receipts"
  diff -ru report "$tmp/history"
  diff -ru sharing "$tmp/receipts"
)
check_manifest SHA256SUMS >/dev/null
echo "Dependency answers, assignments, timing arithmetic and order bounds verified"
