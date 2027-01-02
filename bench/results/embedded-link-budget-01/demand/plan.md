Within one release binary on the pinned 27-tree panel compare
base (4096 split), short (1024 compact), wide (short plus 8192
wide IDs, reuse), narrow (short plus 8192 round-trippable 32-bit
IDs, reuse), demand (same as narrow only after repeat). Five
rotations. Same 2s cooperative deadline and 16 MiB tracked budget,
one active request. Keep all requests and paired failures. The last
four arms share the same short policy to isolate the costs of
adding, narrowing and delaying posting lists. Target smaller
tracked peaks and fewer timeouts than base, especially /137 and
/138 without sacrificing short-only successes. Inspect /126,
151,168,435,638 and 144. Check counts and both binding digests
against all available references. Recheck any new completions.
