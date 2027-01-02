# Reproduction

From this directory, check either archive without the graph using Python
3.11 or newer. The report covers both decoder versions and the wider
admission test.

~~~sh
set -eo pipefail
python3 -B -W error check.py | diff -u report.txt -
~~~

To regenerate, use the original WDBench HDT at an absolute path in HDT.
These commands use macOS arm64, BSD time, a fresh working directory and
the isolated trial workspace. The raw graph and images are not included.
The two projections use the same pinned systematic SPO sample as
[reverse-cap-01](../reverse-cap-01/README.md).

~~~sh
set -eu
here=$PWD
base=$here/../reverse-cap-01
trial=$here/../../vldb/unified/trial
work=$(mktemp -d)
export CARGO_TARGET_DIR=$work/target
cargo +1.100.0 build --locked --release --manifest-path "$trial/Cargo.toml"
bin=$CARGO_TARGET_DIR/release/relation-trial
cd "$work"
echo "d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f  $HDT" | shasum -a 256 -c -
cc -std=c11 -O3 -Wall -Wextra -Werror "$base/project.c" -o project
./project "$HDT"
shasum -a 256 -c "$base/data.sha256"
python3 -B "$base/oracle.py" . >independent.jsonl
python3 -B "$base/check.py" independent.jsonl
python3 -B "$here/run.py" "$base" "$bin"
python3 -B "$here/pack.py"
python3 -B "$here/expand.py" "$bin"
mkdir -p replay/initial
ln -s "$base" reverse-cap-01
cp "$here/initial/events.json.gz" replay/initial/
cp events.json.gz expanded.json.gz "$here/check.py" "$here/panel.py" replay/
cd replay
python3 -B check.py
~~~

To replay the initial decoder instead, use a separate checkout of this
revision. From the trial directory apply
`unzip -p ../../../results/reverse-nibble-01/initial/source.zip | patch -p1`
before building. Run through pack.py in a fresh directory and substitute
the generated events.json.gz under replay/initial. Keep the final round
and expanded archive in replay. Times and RSS vary. Check the invariants
rather than comparing a new machine's timings to the report.
