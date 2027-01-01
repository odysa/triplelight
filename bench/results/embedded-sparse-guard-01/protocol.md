# Sparse guard reuse protocol

Original multiple_bgps/357 first, followed by seven **derived** variants
with just the last predicate changed. Retain the exact same guard,
bridge and output columns. Use all rows including duplicates. No warmup
request on the experimental snapshot. Warm operating-system file caches
and one persistent reader per method in the same binary. Alternate the
starting method for each request and pass. Rotate over two passes, with
120 s per request and no overlapping reads. Report the build query,
first use of each new right predicate and the second pass separately.
Run the two-second limit in fresh readers, count timeouts as failures.
Trace counters and decode reference rows in separate untimed processes.
The reader charge includes shared storage workspace. Query budget is
separate. No saved guard mask is supplied. Test signature overflow with
dense /151 outside the timing comparison.
