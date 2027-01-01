set -euo pipefail
while read -r n count;do
 for kind in ref out;do
   LC_ALL=C sort -S 96M -T scratch "$n.$kind" |shasum -a256 |cut -d' ' -f1 > "$n.$kind.sha"
 done
 cmp "$n.ref.sha" "$n.out.sha"
 test "$(wc -l < "$n.out")" -eq "$count"
 echo "$n ok"
done <counts
