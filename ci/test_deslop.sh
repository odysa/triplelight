#!/usr/bin/env bash
# Fixture test for ci/deslop.sh: runs the wrapper against stub `cargo` and `deslop-please` binaries and checks its exit
# status for each kind of tool output. Needs only bash, sed and grep.
#   bash ci/test_deslop.sh
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/repo/ci" "$tmp/bin"
cp "$HERE/deslop.sh" "$tmp/repo/ci/deslop.sh"
printf '# known findings\nsrc/a.rs: long function\n' > "$tmp/repo/.deslop-please.allow"
cat > "$tmp/bin/cargo" <<'EOF'
#!/usr/bin/env bash
echo "deslop-please v0.1.3:"
EOF
# The stub prints $FIXTURE and exits $FIXTURE_RC; with --update-allow it rewrites the allow file unchanged.
cat > "$tmp/bin/deslop-please" <<'EOF'
#!/usr/bin/env bash
if [ "$1" = "--update-allow" ]; then cp .deslop-please.allow "$2"; exit 0; fi
printf '%b' "$FIXTURE"; exit "$FIXTURE_RC"
EOF
chmod +x "$tmp/bin/cargo" "$tmp/bin/deslop-please"

E='\033'
fail=0
case_() { # name, expected exit status, tool exit status, tool output
  FIXTURE=$4 FIXTURE_RC=$3 PATH="$tmp/bin:$PATH" bash "$tmp/repo/ci/deslop.sh" > "$tmp/log" 2>&1; rc=$?
  if [ "$rc" -eq "$2" ]; then echo "ok   $1 (exit $rc)"; else echo "FAIL $1: exit $rc, want $2"; cat "$tmp/log"; fail=1; fi
}
case_ "plain ok"             0 0   "deslop-please: indexing workspace...\ndeslop-please: ok\n"
case_ "colored ok"           0 0   "deslop-please: indexing workspace...\ndeslop-please: ${E}[1;32mok${E}[0m\n"
case_ "colored error summary" 1 1  "src/b.rs: new finding\ndeslop-please: ${E}[1;31m3 errors${E}[0m\n"
case_ "missing summary"      2 0   "deslop-please: indexing workspace...\n"
case_ "tool failure"         2 101 "thread 'main' panicked at src/main.rs:1:1\n"
case_ "scip failed"          2 0   "rust-analyzer scip failed: exit status 1\ndeslop-please: ok\n"
case_ "colored scip failed"  2 0   "${E}[31mrust-analyzer scip failed${E}[0m\ndeslop-please: ${E}[1;32mok${E}[0m\n"
exit $fail
