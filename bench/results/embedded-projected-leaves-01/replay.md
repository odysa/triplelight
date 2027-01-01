# Reproduction limits and commands

Run the public evidence check from the repository root.

~~~sh
python3 -B bench/results/embedded-projected-leaves-01/check.py
~~~

It verifies both matched file digests, query identities, run order,
deadline accounting, tracked budget, row counts and the ordered ID
digest of each successful response. It does not run the private
engine or reconstruct billions of triples. No original query text,
answer dumps, degree graph or binary is bundled.

## Independent reconstruction

Follow the pinned [WDBench preparation](../../vldb/wdbench/README.md)
to obtain the five source files. The expected full manifest digest
is 29e281fee6dd4002e6dfa561afade14c37754ac20996f8edaf96fceb633ef44e.
Use only the trusted original HDT. The reference is specific to its
layout, dictionaries and two fixed predicate combinations. It shares
the earlier independent HDT parsing header. Keep assertions enabled.
On a little-endian machine with Clang C++20, Bash, Python 3, shasum
and sort supporting -S, use absolute paths from a fresh directory.
Allow space for two copies of the answers and temporary sort runs.

~~~sh
bash "$d/rebuild.sh" "$hdt" "$src"
~~~

Here d points to this result directory and src contains Queries.
The script rechecks the HDT and original file hashes, reconstructs
only the two private requests and verifies complete reference counts
and multiset hashes.

## Embedded run

The full crate patch in source.zip applies to private research
base ef509bf964c476213a7c7d62b74a8a8d6692cb27. The smaller leaves.patch
is an alternative for parent 6a5491c30f1a34ac0e2e32995cd9fea156cf8d53.
Use just one of the patches. Copy both Rust sources from the archive
into bench/vldb/bridge. The tested research revision was
17d5a2585753788bcd3aa2fe0262f13b8f794562.

~~~sh
CARGO_INCREMENTAL=0 cargo +1.100.0 build --release --offline --locked \
  -p triplelight --features server,incidence,degree-bridge --example bridge_ids
~~~

Copy the example as pages into the reference run directory. Supply the
same authenticated degree store and its matching dictionary, support.bin,
traineagerproduce.edges and their trusted.txt and eager.txt SHA-256 values.
The auxiliary input and observed binary digests are in builds.txt.
The launcher uses macOS /usr/bin/time -l. Set DEGREE_DIR to the absolute
store directory and use a clean shell. From the reference directory run

~~~sh
bash "$d/experiment.sh"
~~~

The harness uses persistent readers and rotates one request at a time.
The audit includes typed term decoding and file output. The timed
consumer requests every ID, updates a SHA-256 digest and reports first
row latency. It excludes dictionary decoding, file output, opening the
graph, network and server work. The 1 MiB query ledger excludes process
and graph memory, the external consumer and the separate audit buffers.
RSS includes initialization. The reported spill field excludes the two
external sorts. No system cache eviction was attempted.
