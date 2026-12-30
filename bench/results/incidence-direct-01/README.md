# Building a shared RDF index directly from HDT

**One Mac build took 678.111 seconds for 1,253,567,798 triples, or 1.849 million triples/s.** It rebuilt the term dictionary and the complete segmented graph from [WDBench HDT](https://doi.org/10.5281/zenodo.13741626). Their combined size was **11,090,626,964 bytes, or 8.847 bytes/triple**. Both files matched the corresponding SHA-256 commitments from the earlier four-index store and its conversion.

This answers a construction question. Can a smaller index be built without first creating the redundant orders? Here, yes. Whether the direct importer outperforms another builder on matched hardware remains open.

~~~mermaid
flowchart LR
  H[Original HDT] --> D[Build dictionary and code map]
  D --> T[Retain dictionary]
  D --> P[Translate and sort in three partitions]
  H --> P
  P -->|PSO pipe| W[One predicate at a time]
  W --> I[One segmented graph]
  I --> S[Decode PSO and POS separately]
  S --> A[Check lengths and independent hashes]
~~~

## What was timed

| Sequential stage | Wall seconds | In build |
|---|---:|---|
| Generate canonical dictionary and translation map | 308.496 | Yes |
| HDT producer and segmented writer in one pipeline | 369.612 | Yes |
| Inspect and verify inverse and directory | 45.361 | No |
| Decode and hash PSO | 94.244 | No |
| Decode and hash POS | 113.719 | No |

The construction interval starts just before launching the importer and ends after the map and build stages. It includes worker launches, interstage checks, waiting, directory sync and 2.210 ms outside the two phase clocks. The numeric pipeline includes dictionary rehash, source authentication, one census, three scatter scans, sorting, digesting, backpressure and publication. Its producer and writer overlap. The total through validation, rehashes and final hard links was **948.913 s**. The validation increment of 270.802 s includes gaps between the three checks.

The 13,455,782,866-byte input uses the `derived-55-v1` rules, with one language tag and 54 IRI substitutions. The feeder checks a known PSO digest before releasing the final bytes. This is a dataset-specific test. The independent [prior conversion](../incidence-billion-01/README.md) compared two decoded orders with V5 in lockstep. Here each readback matched the corresponding length of **30,085,627,152 bytes** and SHA-256. The 8,604-predicate directory matched too. Only these two orders were read back here.

## Space and memory

| Component | Logical bytes | Treatment |
|---|---:|---|
| Segmented graph | 8,004,449,712 | Retained |
| Canonical dictionary | 3,086,177,252 | Retained |
| Source translation table | 2,918,431,112 | Intermediate left on disk |
| Map receipt | 692 | Left beside the table |
| Sampled work directory high | 14,009,058,768 | All four files, including staged output |

The sampled allocation high was 14,022,541,312 bytes. Observations count visible regular files once by device and inode. They exclude the source, programs, reports outside the work directory, unlinked files and directory metadata. The numeric producer reported zero scratch disk. The 30.09 GB stream passed through a pipe. The dictionary's 2,393,006,085 compressed run bytes describe in-memory buffers. Sampling cannot rule out transient disk use.

The build's largest sampled sum of child RSS was **5,006,311,424 bytes**. The writer alone peaked at **5,089,968,128** according to `wait4`, showing that samples missed the peak. Adding the two pipeline child maxima gives an upper bound of **8,970,387,456** on their simultaneous summed RSS. This excludes the observer and can count shared pages twice. The 5,038,014,180-byte producer planning charge is separate. The observer slept 180 ms between polls. One-second trace rows are a subset of those polls.

## Controls and failure history

The [four-index V5 import](../vldb-wave48/import.json) occupies 26,451,598,094 bytes including a 170-byte manifest. This two-file payload is **58.07% smaller**. No update log or equivalent serving manifest was built. The historical GCP import took 2,169.78 s. The Linux conversion from already sorted V5 IDs took 317.320 s and excluded dictionary construction. Neither time forms a paired comparison here.

The [first attempt](evidence/first-receipt.txt) finished the map in 313.373 s, then exited 1 because its driver expected empty stderr. The importer produced two valid diagnostic lines. The corrected [driver](source/acquire.py) checked their exact digest and used the updated producer contract. The accepted attempt started in a fresh workspace with identical binaries and regenerated the map. Neither attempt controlled OS cache state. This is one completed Apple arm64 observation with one Rayon thread per child. No general speedup or latency distribution follows.

## Replay

Run `PYTHON=python3.12 sh verify.sh` or use Python 3.14. This checks the [original commitments](evidence/final-receipt.txt), [observations](evidence/observations.json), [recomputed summary](summary.json) and negative tests. It uses the adjacent published references when present. See [Reproduction](REPRODUCE.md) for independent checks, source provenance and the separate fresh-build recipe.
