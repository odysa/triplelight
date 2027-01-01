set -euo pipefail
test "$(shasum -a256 "$1" | cut -d' ' -f1)" = d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f
clang++ -std=c++20 -O3 oracle.cpp -o oracle
/usr/bin/time -l ./oracle "$1" <spec >counts 2>oracle.err
SLOTS=4096 DUMP=1 SECS=300 bash page.sh allfullsplit wide4off128 bindings-1024 <extra.in >audit.tsv 2>audit.err
while read -r n count;do
 for kind in ref out;do
   LC_ALL=C sort -S 96M -T scratch "$n.$kind" |shasum -a256 |cut -d' ' -f1 > "$n.$kind.sha"
 done
 cmp "$n.ref.sha" "$n.out.sha"
 test "$(wc -l < "$n.out")" -eq "$count"
done <counts
SECS=120 python3 -B run.py transfer one-4096,split-4096 2 >transfer.log 2>&1
