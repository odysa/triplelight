Full original WDBench, all 2658 keys, prior fullband order, same binary.
Compare short physical merge rows with 128 MiB graph vs capped adaptive
replay with 112+16 MiB. Same directed table, persistent readers, 16 MiB
operator cap, 2s request deadline including ID delivery, no cache reset,
alternate first position. Keep failed prefixes. Compare common completions,
prior successes, and prior independent HDT counts. No HTTP or main claim.
