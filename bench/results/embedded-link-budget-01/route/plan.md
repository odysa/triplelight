The forced pivot study motivated this test on the same 27 trees,
not a holdout. Three passes, three arms, 2s and 16 MiB. Compare
4096 split short baseline, compact 1024 plus narrow demand and
the latter with guarded caching and optional reversal. Only consider
unordered projected trees with a single free list and constants on
the driver excluding the bridge, one unconstrained free list opposite,
at least 1 MiB available and an exact smallest constant-prefix count
between 2 and 512 inclusive. These bounds are heuristic. Expect 168
to benefit without reversing 167 or 212. Match multisets across
directions and both digests for unchanged plans. Report all failures
and any reservation increases. No default change.
