# Admission fallback

After the 256 KiB fixed choices, compare original 4096 slot full-width,
1024 slot full-width, and the adaptive 4096 slot request in a fresh
binary under the same tight cap. Adaptive tries the full charge first.
When denied it searches powers of two down to 256 compact entries with
nominal size bounded by one sixteenth of remaining memory. The extra
headroom is an experimental policy choice. No probe history is used.
Repeat the same rotation and do not pool with earlier trial timings.
