set -euo pipefail
sed 's/env -i TL_PICK/env -i TL_WORK=1 TL_PICK/' page.sh >trace.sh
SLOTS=4096 DUMP=1 SECS=120 bash trace.sh allfullsparse wide4off128 bindings-1024 <family.in >audit.tsv 2>audit.err
while read -r n count; do
 for kind in ref out;do
   LC_ALL=C sort -S 96M -T scratch "$n.$kind" |shasum -a256 |cut -d' ' -f1 > "$n.$kind.sha"
 done
 cmp "$n.ref.sha" "$n.out.sha"
 test "$(wc -l < "$n.out")" -eq "$count"
done <counts
grep 'centers rows=' audit.err
