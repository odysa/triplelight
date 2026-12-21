# Sizing the stitched subject grammar

The separate census predicts the structural inputs to construction on a
machine where allocating the entire relation might fail. It builds no index.

```text
Before
  SPO → batches → provisional spans and boundary corrections in RAM
              └─→ sorted token runs on disk → merge → packed index → counts

After, sizing only
  SPO → one bounded star + preceding active labels → exact C, H, H0, J, K
  POS → last (predicate, object) pair             → exact D, P
```

From the radical directory, compile the standalone program and its comparison
against the actual streamed builder.

```sh
rustc +1.100.0 --edition=2021 -D warnings -O study/fixtures/census.rs -o /tmp/census
rustc +1.100.0 --edition=2021 -D warnings --test study/fixtures/census.rs -o /tmp/census-test
/tmp/census-test --test-threads=1 --exact tests::canonical_and_physical_pos_with_short_reads tests::census_agrees_with_build_across_every_three_star_pattern_and_seam
/tmp/census spo input.spo 65536
/tmp/census pos input.pos
```

All records contain three little-endian u64 values. Use `-` for stdin.
`spo` reads canonical [S,P,O] ordered by SPO, including the headerless
production dump. `pos` reads [P,O,S] in POS key order, as emitted by
`TripleBatch.cols` from a native POS scan. `pos-spo` instead takes canonical
[S,P,O] records sorted by POS. Each pass rejects decreasing keys or short
records and collapses consecutive duplicates. Verify that both passes read the
same graph and agree on distinct rows. Sortedness alone cannot authenticate
an order or detect an entire missing record. Sizes exclude the input dump.

For cap b, greedily pack consecutive complete stars up to b edges. A star of
degree above b is a singleton with no sharing across either neighbor.
Each such star adds one provisional and one final head and its degree to C.
For ordinary stars merge the sorted active and entering labels. A new label
starts a token, and an unmatched old label ends one. Count unique first
subject ranks among runs ending at the same rank to obtain final heads H.
Each token ends provisionally at its first batch seam or earlier natural end.
Counting unique starts among those provisional endings gives H0. Every
continuation across a seam adds one extension J. The first continuation for
a token adds one patched slot K. A boolean on its active entry suffices.

The default b is 65,536. The cap may be 1 to 1,048,576. SPO retains one
bounded star, two active layers and two ending buffers, each O(b), even for a
larger giant. Merging costs O(N) plus sorting the ending ranks in batches
of at most b. POS retains O(1) state. Both use a 1 MiB input buffer and
write no scratch. Counts, sizes and maximum ranges are exact for this
construction policy. The model for resident memory also needs allocation
overheads and phase overlap. The caps do not imply a memory limit for
the index builder itself.
