# Hardened compact-directory replication on 1,000,717 POS fixture triples

Ten consecutive blocks, five arms, 50 scheduled loads. Follow plan-small.json with four workers, 2 GiB advisory budget and separate verification. Sample disk every 10 ms. Hash reads precede the launch, input pages may be warm. Exclude the 36,109-row smoke run.

Count distinct triples per second and all six files per image. The primary comparison is offsets to patched-unset. Paired controls include clean/unset, literal/unset, repeat/literal, offsets/repeat and offsets/clean. Report geometric means of per-block time ratios, losses, memory and sampled scratch. Preserve failures. No retries or replacements. Same boot and 12 GiB cgroup limit.

Verify snapshots one by one, then compare six-file hashes within mode and across V5 controls. Independently check directories and byte projections. This synthetic distribution cannot predict other workloads.
