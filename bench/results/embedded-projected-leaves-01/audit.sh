set -euo pipefail
cat 435.in 151.in | DUMP=1 SECS=300 bash page.sh allfullshort wide4off128 bindings-1024 >audit.tsv 2>audit.err
for k in 435 151;do
 LC_ALL=C sort -S 96M -T scratch "$k.out" |shasum -a 256 |cut -d' ' -f1 >"$k.out.sha"
 cmp "$k.ref.sha" "$k.out.sha"
done
