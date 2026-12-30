#!/bin/sh
set -eu
cd "$(dirname "$0")"
if command -v sha256sum >/dev/null 2>&1; then
    sha256sum -c SHA256SUMS
else
    shasum -a 256 -c SHA256SUMS
fi
PYTHON=${PYTHON:-python3}
check() { "$PYTHON" -IBS -Werror "$@"; }
check test.py
seen=
while read -r profile seal extra; do
    test -z "$extra"
    case "$seen:$profile" in
        :tiny) seen=tiny ;;
        tiny:all) seen=all ;;
        *) echo "unexpected or repeated profile" >&2; exit 1 ;;
    esac
    check audit.py "$profile.json" "$seal" --profile "$profile" "$@" | cmp - "$profile.md"
done < seals.tsv
test -n "$seen"
if test "$seen" = tiny; then
    test ! -e all.json && test ! -e all.md || exit 1
fi
printf 'Verified through %s.\n' "$seen"
