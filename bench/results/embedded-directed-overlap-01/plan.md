Private feasibility check after #869. Select K=256 predicate IDs by
number of distinct subjects, tie-break on HDT predicate ID. No workload
filter. From packed y, p, z (no object values) compute for every
selected pair (a,b) the exact count sum_s [d_a(s)>0] d_b(s).
Use uint32 only when the graph size proves all cells fit. Compare to
a second direct traversal that reads all objects for eight independent
reference pairs. Report prefix K coverages, bytes and additive scan
cost relative to counting only, not full database ingestion.

After seeing exact overlap diagnostics compare normal, parity and
directed in the same build with the same read-only metadata loaded
on all arms. Three rotations, same 25 cases and previous request
settings. No new holdout or performance claim. The co-occurrence
table excludes queries from predicate selection. Charge this extra
shared table separately from the query peaks and graph cache.
Fallback to the original orientation for unsupported directions and
missing statistics. All answers still require a full join.
