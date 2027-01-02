# Paired grouped probe

Keep the 57 derived single-center COUNT queries from the forest study in
their original order. Run the same binary with owned or borrowed group
digits. Alternate which persistent reader goes first by query and invert
that order on a second pass. Do not change the ID/count digest, two-second
timeout, or 1 MiB request budget. Retain both raw logs. Report all paired
outcomes, elapsed time including failures, partial groups, peak reservations,
RSS and spill. Compare successful digests with other successes for that
query, and counts with independent HDT cardinalities. Check whether gains
repeat for the same requests. This workload is selected from original
timeouts and cannot establish an improvement for the original queries.
