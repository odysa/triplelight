# Twelve sweeps withheld after a missing launch digest

This follow-up to the [paid-pivot implementation](https://github.com/odysa/triplelight/pull/747)
used the 1,253,567,798-triple Linux graph. A combined star and guarded-loop policy
with the historical chain setting was arm A. Arm B added only `TL_MEMORY_CHAIN=paid-pivots`.
The two interfaces were embedded Rust IDs and HTTP. Each full sweep had 2,658 assignments.

All 12 sessions in [the failure ledger](sessions.csv) remain **unscored and withheld**. The launch record reports exit code 141 and an empty console. The retained packet has a local completion marker and an index. The independent index digest required from the launcher is unavailable. The capture-wide check therefore failed for every session. `failed_missing` means the digest was missing. No digest mismatch was established, and the exit code alone does not establish a cause.

| Phase | Sessions | Assigned per session | Assigned | LF-terminated lines |
| --- | ---: | ---: | ---: | ---: |
| Gate | 4 | 30 | 120 | 120 |
| Diagnostic | 4 | 72 | 288 | 288 |
| Full | 4 | 2,658 | 10,632 | 10,632 |
| Total | 12 | | 11,040 | 11,040 |

In registered order, each phase used A IDs, B IDs, B HTTP and A HTTP. A binary line count and an independent `wc -l` count agreed for every sample file and the 12-line journal. Each file ended in LF and had zero blank lines. All sample counts matched the registered assignments and the copied inventory.

These checks establish physical line counts only. They cannot verify record identities, uniqueness, contents or custody. No official replay or scoring took place. A digest computed after transfer cannot supply the missing independent launch record.
