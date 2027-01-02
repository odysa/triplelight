Use the 27 original connected non-star tree queries, previous auxiliary
files, and all three cyclic launch rotations from the 16 MiB panel of
embedded-link-compact-01. Increase only the requested primary cache slots
for split entries. Compare 4096, 16384, 65536 in one build with the same
local one-eighth allocation guard, 16 MiB tracked budget and two-second
deadline. Test whether the near-cutoff /126 case consistently finishes.
Report all 243 observations including regressions, completions per engine
second, peaks, spills, all deadlines and delivery counts. No promotion
based on a single panel. Check exact answers of each complete request
against the independent HDT counts and available prior digests.
