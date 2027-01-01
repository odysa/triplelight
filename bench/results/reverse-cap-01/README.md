# How many reverse lists must be materialized?

The [one-list control](../../vldb/unified/trial/reverse_study/single.md) saved directory comparisons but exposed a large reconstruction cost when requests moved to a different key. The new experimental builder takes a minimum run length and a byte budget. It includes every posting forced by the 1.5× nominal full-scan limit, accounts for the increased lookup cost and refuses to build if the budget is insufficient. See the [algorithm, proof and protocol](method.md).

## Results on a 100M projection

| Reader | Lists | Index bytes/triple | Build M rows/s | Build RSS MiB | Median packet ms |
|---|---:|---:|---:|---:|---:|
| D-lists | 2 | 5.99878 | 1.731 | 5369.55 | 10,699.06 |
| Certified, paired with D-lists | 4 | 6.02966 | 1.729 | 5615.30 | 57.20 |
| D-tier | 31 | 6.15446 | 1.621 | 5857.86 | 55.58 |
| Same certified image, paired with D-tier | 4 | 6.02966 | 1.729 | 5615.30 | 55.95 |

Each pair alternated launch order over four rounds. These are sums of 32 related operations per round, excluding open time. Each of the four runs with at least 500,000 subjects receives a scan, bounded range, seek and count in both POS and OPS. Full scans dominate. D-lists missed two runs and reached 3,055.64× nominal read amplification. Protection added 3,088,362 bytes versus D-lists and increased build RSS. Relative to D-tier the certified directory saved 12,479,454 bytes, about 2.03% of the index, and the median packet took 0.68% longer. D-tier also covers smaller runs outside this packet. Both build rates and RSS are single measurements. All qualifying real runs in this study required materialization. These data cannot establish an advantage over an equally targeted degree cutoff.

With a stricter minimum of 781,250, two postings suffice. The exact calibration visited 7,637,810 rows including the samples. Prefix stopping visited 5,248 and wrote the same bytes as both full calibration and D-lists. Build wall times were 87.04 and 56.62 seconds respectively. D-single paid 2,903.44× on an omitted run. At 1M with a 5,000-row minimum, 211,436 bytes sufficed and 211,435 failed before writing an image. At 1,000 rows the required 370,632 bytes exceeded the 275,803-byte format ceiling.

These are local relation experiments on systematic SPO samples using raw HDT ranks. They exclude RDF parsing, dictionary bytes, SPARQL evaluation and HTTP. Cache state was uncontrolled. Nominal bytes are reader charges. The bound does not cover physical disk traffic, elapsed time or arbitrary requests.

## Replay

From this directory, Python 3.11+ can check archived proofs and timings without the graph.

~~~sh
python3 -B check.py
~~~

The compressed JSON contains independent reference digests, key sets, issued queries, original proof and timing events, build reports, maximum build RSS in bytes and admission records. For the narrow panels, cap denotes the historical full calibration and early the current prefix builder. For the wider panels, cap denotes the prefix builder. The wider panels reuse the original D-lists build report. The verifier enumerates all possible subsets of these small directories and checks 320 proof and 1,152 timing records. Archived digests alone cannot validate the source data.

To repeat with the original WDBench HDT, supply an absolute HDT path. Use a fresh directory on a little-endian 64-bit host. The fixture generator is specific to this exact file. The example uses the trial workspace's default target directory. The measured binary used Rust 1.100.0 on macOS arm64.

~~~sh
set -eu
here=$PWD
trial=$here/../../vldb/unified/trial
cargo build --locked --release --manifest-path "$trial/Cargo.toml"
work=$(mktemp -d)
cd "$work"
echo "d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f  $HDT" | shasum -a 256 -c -
cc -std=c11 -O3 -Wall -Wextra -Werror "$here/project.c" -o project
./project "$HDT"
shasum -a 256 -c "$here/data.sha256"
python3 -B "$here/oracle.py" . >independent.jsonl
python3 -B "$here/check.py" independent.jsonl
for size in 1m 100m; do
  python3 -B "$here/replay.py" "$trial/target/release/relation-trial" "$size.bin"
done
~~~

The new oracle uses cancellation of 201 distinct keys followed by exact counting. This checks the original sorted-key reference independently. The replay builds the current variants, including the original controls, and verifies image hashes and answers after reopening. It runs one timed pass per reader. The historical full calibration is available as recorded evidence only. For a new four-round comparison run the same time commands on the saved images in alternating order. The admission CLI is `relation-trial D-lists certify SPO IMAGE MIN_SUBJECTS BYTE_BUDGET`. Use D-lists for subsequent proof and time calls.
