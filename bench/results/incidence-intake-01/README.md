# Billion-triple intake on one Mac

**8 of 8 scheduled builds passed the metadata and semantic checks.** Each build uses 1,253,567,798 triples from the same derived-55-v1 HDT interpretation, with one language tag and 54 IRI substitutions. The [source and registered protocol](../incidence-intake-source-01/README.md) fix the two writers and the choice between staging a code file and using a pipe. This report covers construction through the driver’s terminal sampling boundary. Independent verification and publication occur later.

## Observations in acquisition order

| Slot | Writer | Transport | Status | Wall s | Logged CPU s | M triples/s | Group RSS GiB | Work GiB | Transient GiB |
|---:|---|---|---|---:|---:|---:|---:|---:|---:|
| 0 | SEG | file | accepted | 678.143401 | 611.584979 | 1.848529 | 5.292 | 13.047 | 10.173 |
| 1 | HELD | pipe | accepted | 664.822368 | 609.041388 | 1.885568 | 4.190 | 8.192 | 5.318 |
| 2 | SEG | pipe | accepted | 681.098017 | 616.288381 | 1.840510 | 4.968 | 10.329 | 7.454 |
| 3 | HELD | file | accepted | 676.851300 | 612.966984 | 1.852058 | 3.896 | 10.910 | 8.036 |
| 4 | HELD | file | accepted | 675.778392 | 606.693727 | 1.854998 | 4.174 | 10.910 | 8.036 |
| 5 | SEG | pipe | accepted | 692.151847 | 618.155992 | 1.811117 | 5.686 | 10.329 | 7.454 |
| 6 | HELD | pipe | accepted | 673.552780 | 613.136121 | 1.861128 | 3.720 | 8.192 | 5.318 |
| 7 | SEG | file | accepted | 658.494580 | 608.873286 | 1.903687 | 5.109 | 13.047 | 10.172 |

Wall includes dictionary work on both routes. Throughput divides the same triple count by this full interval. The file route has a separate map phase. The pipe route does that work inside the producer. Comparing the two build phases alone would drop the file route’s map cost. CPU is the sum of user and system times reported by direct waits. The pipe importer has no independent CPU receipt. Concurrent phases and producer subclocks must not be added to wall.

| Slot | Map s | Build s | Driver gap ms | Feeder s | Code handling s | SEG writer s | CPU / wall |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | 313.712070 | 364.428717 | 2.614 | 361.654015 | 3.910977 | 364.199442 | 0.901852 |
| 1 | NA | 664.818240 | 4.127 | 663.990143 | 304.378279 | NA | 0.916096 |
| 2 | NA | 681.097093 | 0.924 | 680.481208 | 312.937590 | 680.834375 | 0.904845 |
| 3 | 320.325065 | 356.523795 | 2.441 | 354.325551 | 4.005902 | NA | 0.905615 |
| 4 | 317.144143 | 358.631769 | 2.480 | 356.438622 | 4.644986 | NA | 0.897770 |
| 5 | NA | 692.151000 | 0.847 | 691.617713 | 309.281336 | 691.965103 | 0.893093 |
| 6 | NA | 673.551946 | 0.835 | 672.764285 | 307.742453 | NA | 0.910302 |
| 7 | 306.953857 | 351.537841 | 2.882 | 349.191647 | 3.706156 | 351.329627 | 0.924644 |

Map plus build plus the driver gap equals construction wall. Code handling is inside the feeder clock and can include waiting for the importer. The SEG writer clock includes time waiting for input. HELD logs counters without an equivalent internal duration. Its direct wait record is in [processes.tsv](processes.tsv). The CPU ratio uses logged child seconds only. It cannot distinguish scheduling delay, blocked I/O and resource overlap.

RSS, work and transient are sampled peaks. Work includes the dictionary, image being built or completed, code file if present, map metadata and any other named scratch at a given sample. Transient includes scratch and the staged image. See [storage.tsv](storage.tsv) for logical and allocated peak and terminal bytes. Sampling can miss short-lived files and processes.

## Paired wall differences in seconds

Positive means the first named choice took longer. Slots 0–3 form the first block. Slots 4–7 reverse the order. The mean weights both blocks equally. The interaction subtracts the SEG transport difference from the HELD transport difference.

| Contrast | First | Reverse | Mean |
|---|---:|---:|---:|
| Pipe minus file, SEG | 2.954616 | 33.657267 | 18.305941 |
| Pipe minus file, HELD | -12.028933 | -2.225611 | -7.127272 |
| HELD minus SEG, file | -1.292100 | 17.283812 | 7.995856 |
| HELD minus SEG, pipe | -16.275649 | -18.599066 | -17.437358 |
| Pipe minus file, averaged over writers | -4.537159 | 15.715828 | 5.589335 |
| HELD minus SEG, averaged over transports | -8.783875 | -0.657627 | -4.720751 |
| Transport difference in HELD minus transport difference in SEG | -14.983548 | -35.882878 | -25.433213 |
| HELD pipe minus SEG file, both choices changed | -13.321033 | 15.058200 | 0.868584 |

The two blocks gave different signs or a tie for HELD minus SEG, file. The reverse order balances a linear drift by slot position. Cache state, nonlinear drift and competing work remain uncontrolled. These are descriptive results on one host. No cache flush or device durability measurement was established.

## Background sensitivity

Small documentation and fixture checks were allowed during construction. A metadata check during slot 0 took 1.3 s. Documentation and checksum work during slot 5 took 0.6 s. A synthetic source check and directory listing during slot 6 took about 0.9 and 1.5 s. All four exceeded the preferred 0.5 s per command. The OS and interactive UI could also compete with the build.

No overlap penalty was measured. The first scenario subtracts 1.3 s from slot 0 alone. The next two columns vary every observed wall independently by up to ±0.5 s. A separate calculation uses the four reported durations together. If each delayed its slot by its full duration, the mean pipe contrast between HELD and SEG would move by (0.6 − 2.4) / 2 = −0.9 s. The file contrast would move by 1.3 / 2 = +0.65 s. The interaction would move by −1.55 s. These hypothetical changes illustrate sensitivity. All reported observations retain the recorded times. Actual interference is unknown in both blocks.

| Mean contrast | Slot 0 scenario s | Low s | High s |
|---|---:|---:|---:|
| Pipe minus file, SEG | 18.955941 | 17.305941 | 19.305941 |
| Pipe minus file, HELD | -7.127272 | -8.127272 | -6.127272 |
| HELD minus SEG, file | 8.645856 | 6.995856 | 8.995856 |
| HELD minus SEG, pipe | -17.437358 | -18.437358 | -16.437358 |
| Pipe minus file, averaged over writers | 5.914335 | 4.589335 | 6.589335 |
| HELD minus SEG, averaged over transports | -4.395751 | -5.720751 | -3.720751 |
| Transport difference in HELD minus transport difference in SEG | -26.083213 | -27.433213 | -23.433213 |
| HELD pipe minus SEG file, both choices changed | 1.518584 | -0.131416 | 1.868584 |

## Evidence

The expected paired payload is 11,090,626,964 logical bytes for SEG and 8,796,333,372 for HELD, including the same 3,086,177,252-byte dictionary. The file route additionally stages 2,918,431,112 code bytes outside the pair. Accepted builds agree with the reference PSO commitment. SEG uses whole-image byte equality under the historical reader. HELD additionally has a separate two-order readback receipt for 8,604 predicates. The receipts attest to the numeric relation and dictionary. They do not test arbitrary queries.

[Methods and replay](METHODS.md) describe the exact clocks and checks. [Observations](observations.tsv), [phase windows](phases.tsv), [processes](processes.tsv), [paired values](pairs.tsv), [all contrasts](effects.tsv), [reverse repeats](repeat.tsv) and [sensitivity](sensitivity.tsv) retain the raw signs and any losses. The [binding](binding.json) includes the acquisition commitments and the source packet pin.
