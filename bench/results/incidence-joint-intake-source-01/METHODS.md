# What the crossing can establish

## One additional summary per predicate

Let n denote the number of edges in the frame and g the number of distinct objects. For the edge (s,o), d is the outdegree of s and e is the indegree of o in that frame. H[d,e] counts the edges with that pair. Its row and column sums are d times the number of degree-d subjects and e times the number of degree-e objects.

The [writer](writer/src/main.rs) reads the same strict PSO sequence as the control. Before releasing the subject array it records a bitmap of adjacent equal subjects. The [row visitor](writer/src/census/rows.rs) recovers the degree and span of each run. Ranking object labels and computing their indegrees are shared writer operations. The [census](writer/src/census.rs) constructs both degree spectra, selecting a maximum-mass row and breaking ties by smaller degree. It counts the observed cells of every other row using the existing labels and indegrees. For each column, the known column mass less the counted cells in that column is precisely its missing pivot cell. If there is just one column then row masses already determine the complete table. The emitted representation keeps every positive cell, including cells obtained by subtraction.

A visit is a lookup of a ranked object's degree for this extra table. All edges still enter the underlying encoder and contribute to the marginal counts. Visits plus skipped incidence equal n. With multiple columns, skipped incidence equals the pivot mass. With one column, all n are skipped. Rows with a single degree class and multiple columns also need zero explicit edge lookups. Building the class arrays, walking bitmap runs, filling the dense counter rectangle, emitting positive cells and flushing files all cost work. This comparison measures the whole writer change. It cannot isolate a causal time saving from pivot selection alone.

The registered treatment bitmap has 8 ceil(n/64) bytes. The counters have 4 r c bytes for r subject-degree classes and c object-degree classes. For each frame the verifier independently checks the bound below, using the control's reconstructed charge D. M denotes 2²⁰ bytes.

~~~text
B = 8 ceil(n/64)
C = 4 r c
workspace = 8 M + max(D + B, 32 M + 8 n + 4 g + B + C)
workspace <= 2304 M
~~~

The extra 8 MiB allowance covers streams, class metadata and scratch. This declared bound is separate from measured process RSS. The original admission recomputed sorted occupied cells, degree-class masses, divisibility, pivot choice and skip counts against the complete TLJDM001. Reader replay repeats the frame lengths, allocation arithmetic, cardinalities, prior geometry and diagnostic checks. The optional independent joint file also permits a fresh cell audit.

## Clocks and sampling

The source HDT occupies 13,455,782,866 bytes. Its validated transformation, term substitutions and numerical feed are common to both arms. The code payload represents 364,803,889 eight-byte codes transferred through a pipe. The registration rejects sampled code-file spills. The producer receives a 6,144 MiB budget and nine prefix bits.

The parent starts the construction clock before launching the pipe phase and stops after its completion record. This includes import, hashing by the feeder, ordering, both writer outputs when applicable, synchronization and terminal sampling. The imported dictionary preflight is nested in codes_ns. The feeder and writer run concurrently. The importer is the producer's child. Never add their elapsed clocks. Admission and reclamation are recorded separately after construction. Neither measures rebuilding a service, running SPARQL, or loading previously generated tables.

The inherited monitor sleeps about 180 ms between polls. Samples group Darwin process RSS, count named files once per inode, and report coincident totals before taking maxima. Allocation uses 512-byte block units. Scratch includes other names and any map spill. Transient adds staged writer files. Logical final includes the dictionary, map receipt, image and, for B, table plus statistics. Product bytes include only the dictionary, image and any joint table. The source, retained records and scratch do not enter product bytes. Sampled RSS can double-count shared pages and miss short peaks. Files removed between samples and unlinked allocations can escape observation. Direct child wait4 peaks are separate high-water marks. The outer one-second disk watcher records a separate floor. See [acquisition limits](protocol/README.md#resource-and-timing-boundaries).

## Exact four-slot contrasts

Denote slot observations by y0, y1, y2 and y3 in order A, B, B, A. The two paired deltas are y1−y0 and y2−y3. A positive elapsed-time delta is slower. Their arithmetic mean estimates the difference in arm means. The ratio divides the sum in B by the sum in A. The crossed table retains both differences and their difference. It keeps the numerator of twice the mean difference as an integer.

For construction time only, the residual table reports a descriptive least-squares fit with an intercept, treatment indicator and linear slot index. Let x = (−3,−1,1,3), T = Σ xᵢ yᵢ and Uᵢ = yᵢ + y₍₃₋ᵢ₎. The per-slot slope is T/10 and the fitted time is Uᵢ/2 + xᵢ T/20. The reported residual is twenty times observed minus twenty times fitted. Orthogonality follows since each arm's centered slot scores sum to zero. The four residuals must sum to zero within each arm and have zero inner product with x. This leaves one residual degree of freedom. The treatment indicator is perfectly confounded with any symmetric end-versus-middle effect, including a quadratic drift. No standard errors, significance claims, cache reset or cold-start interpretation follow.

## Receipt boundary

The private verifier requires all four accepted arm records in exact order, one registered binary per arm, the original commands, monitored disk guards, verified output identity and release markers. The projector carries across only allowlisted numeric fields, two finite worker identities and SHA-256 commitments. The per-slot sample and disk traces and one byte-identical B diagnostic are independently parsed before publication. No compiler path, host or inode table, raw command, RDF term or worker diagnostic is copied from the run. The fixed earlier build history uses symbolic paths.

Public replay derives the expected writer ledger from the [plan and numeric receipts](../incidence-coarse-source-01/README.md), regenerates feeder and monitor bytes, replays every sample and rebuilds the record seals. The start record and admission inode table remain opaque digest commitments. The registration remains a commitment. Each verified summary, accepted digest, paired contrast and byte of the historical closing JSON is reproducible. This hash chain assumes trusted detached pins. It provides no independent measurement of worker execution and cannot restore deleted payload bytes.
