A separate reader-reuse test after #871. Retain each reader for three
consecutive passes over the same eight generated queries. Three independent
launch rotations, two-second deadline. Report cumulative successful
throughput after 1, 2 and 3 passes including measured incremental
projection build time. No cold-cache claim. Include every timed failure.
Check completed answers against #870. Baseline and projected readers
retain the same graph caches. Peak RSS reported per process.
