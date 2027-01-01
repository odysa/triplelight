# Repeated right neighbors on projected WDBench chains

Use unmodified multiple_bgps/151 and /435 selected from the two exact
guarded chains whose predicate pairs were already measured. Test
ID production with the embedded query_star_factors API. Consume every
rank in x1,x2,x3 order. Count rows and hash little-endian 64-bit IDs.
Run the new build throughout, one persistent process per configuration
and one outstanding request. Warm local filesystem. No HTTP timings.
Use 128 MiB graph target, 1 MiB tracked query budget, eight Rayon threads.
The consumer's small buffers, graph and process runtime are separate.

1. Validate one short-list run, 1024 slots, with dictionary decoding,
   300 s timeout, sorted full bags against direct SPO HDT enumeration.
   Audit elapsed time is excluded, concurrent local checks allowed.
2. Rotate one-1024, short-1024 and one-4096 across three passes, 120 s
   per request. Slot array targets 24, 48, 96 KiB. The larger single
   table controls for extra capacity, it is not byte matched.
3. Repeat under two seconds. Report failures including partial row
   counts, never substituting progress for completed answers.

No speed claims for ordinary flat SELECT or untested data. Preserve all
cases. A second independent run is needed before any default change.
