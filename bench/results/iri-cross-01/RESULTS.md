# When does candidate order pay off?

On **types4**, ordering products by subject made the legacy plan slower in all 48 matched comparisons. That ordering also kept a merge available. When the merge could gather selected objects directly from compressed frames, the ordered plan beat ordinary postings in **41 of 48** comparisons. All six API and pass combinations favored it on geometric mean time. The effect depended on the query. On types3, the CLI selected a cursor under both orders. On the full mix with gather requested under both orders, **30 of 48 totals were slower** with ordered input.

A separate controlled comparison tests the value of extracting fewer rows. On the two dispersed feature queries the CLI diagnostics visited every considered frame under both gather and decode. Both methods reported identical read-call and byte counts for each query. Gather still beat decode in **95 of 96** paired requests. This makes a useful distinction between avoiding a block read and avoiding the expansion of rows inside that block.

![Matched duration ratios for compressed access, candidate order and the same gather request under both orders](ratios.svg)

These four panels are exploratory measurements of an opt-in build on one generated graph. The experimental patch failed its structure check. All 4,860 answers matched the typed, ordered references, including 972 guard calls. There were 3,888 timed requests across three APIs, with 2,430 processes including the guards. Separate CLI observations support the proposed mechanism. They do not prove the operator taken in every timed process.

**Reading the tables.** Lower trial/control ratios favor the trial. Each API column shows the geometric mean of eight paired duration ratios. Sum adds the three case times within a block before division. Slower counts paired losses across the six columns. Max is the largest observed ratio among those 48 comparisons. A first request follows setup in a new process. Repeat uses the same process. OS pages can already be warm.

## D · Changing order and access together

Two seeds read the same predicate–object lists. Postings concatenates them in object order. Ordered interleaves them by subject ID. This matters because the next query operation joins products to makers. In [separate CLI runs](routes.tsv), types4 reached a merge after ordered seeding and a cursor after object-major seeding. The latter path had no gather marker, even when gather was requested.

| Case | Duration ratio | IDs first | IDs repeat | Owned first | Owned repeat | HTTP first | HTTP repeat | Slower | Max |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| types4 | ordered/postings | 1.714 | 1.418 | 1.523 | 1.412 | 1.636 | 1.439 | 48/48 | 2.229 |
| types4 | ordered-checked/ordered | 0.924 | 0.743 | 0.933 | 0.765 | 0.952 | 0.887 | 10/48 | 1.609 |
| types4 | ordered-checked/postings | 1.583 | 1.054 | 1.421 | 1.081 | 1.558 | 1.277 | 45/48 | 2.030 |
| types4 | ordered-gather/ordered | 0.492 | 0.654 | 0.501 | 0.662 | 0.482 | 0.663 | 0/48 | 0.863 |
| types4 | ordered-gather/postings | 0.844 | 0.927 | 0.763 | 0.935 | 0.789 | 0.954 | 7/48 | 1.304 |
| types4 | ordered-gather/postings-gather | 0.876 | 0.987 | 0.805 | 0.947 | 0.814 | 0.934 | 10/48 | 1.215 |
| types4 | postings-gather/postings | 0.963 | 0.940 | 0.948 | 0.987 | 0.969 | 1.022 | 23/48 | 1.251 |
| types3 | ordered-gather/postings-gather | 1.164 | 1.207 | 1.061 | 1.228 | 1.230 | 1.240 | 43/48 | 1.495 |
| feature7 | ordered-gather/postings-gather | 0.942 | 0.981 | 1.044 | 0.986 | 0.959 | 0.915 | 26/48 | 1.428 |
| sum | ordered-gather/postings-gather | 0.982 | 1.036 | 0.971 | 1.031 | 0.981 | 0.979 | 30/48 | 1.219 |
| sum | ordered-gather/postings | 0.758 | 0.878 | 0.734 | 0.871 | 0.733 | 0.936 | 3/48 | 1.054 |

The reference matters. Ordered-gather divided by postings was 0.733–0.936 on the three-query total. That comparison also enables gather for feature7, which has no IN filter. Requesting gather on **both** sides changes the total ratio to 0.971–1.036. On types4 alone, the same-request ratio remained below one in each API and pass mean, with 10 paired losses. On types3 that comparison went the other way, with 43 of 48 losses. These measurements suggest pricing the order and the next access method together. They give no general threshold for choosing a seed.

### How much does the access change depend on the seed?

For types4, each interaction divides the access change under a given seed by the same change under ID membership. Each change is measured against that seed's legacy access within the same block. Values below one mean the access request helped proportionally more under the named seed.

| Seed | Change | IDs first | IDs repeat | Owned first | Owned repeat | HTTP first | HTTP repeat |
|---|---|---:|---:|---:|---:|---:|---:|
| ordered | checked | 0.926 | 0.779 | 1.090 | 0.990 | 0.851 | 0.981 |
| ordered | gather | 0.642 | 1.165 | 0.718 | 1.326 | 0.584 | 1.129 |
| postings | checked | 1.117 | 1.001 | 1.078 | 1.239 | 0.913 | 1.096 |
| postings | gather | 1.255 | 1.675 | 1.359 | 1.976 | 1.173 | 1.740 |

Gather helped ordered seeding proportionally more on the first call and less on repeat. The postings interactions also include route availability. The cursor on types4 did not execute a gather in the CLI diagnostic. [All block interactions](D/interactions.tsv) include both controls and the full mix.

### Negative control for seed settings

Feature7 contains no IN expression. Holding access fixed, compare the largest to the smallest of the three observed durations within each block. The columns show the geometric mean spread. The maximum is over all blocks and API/pass combinations for that access. Selecting extremes forces this statistic to be at least one. It describes variation and does not estimate a treatment effect.

| Fixed access | IDs first | IDs repeat | Owned first | Owned repeat | HTTP first | HTTP repeat | Maximum |
|---|---:|---:|---:|---:|---:|---:|---:|
| legacy | 1.111 | 1.150 | 1.126 | 1.106 | 1.157 | 1.201 | 2.287 |
| checked | 1.232 | 1.098 | 1.269 | 1.090 | 1.162 | 1.254 | 2.084 |
| gather | 1.115 | 1.132 | 1.167 | 1.103 | 1.209 | 1.329 | 3.423 |

[Raw control spreads](D/feature7-spread.tsv) · [D quantiles, losses and contributions](D/RESULTS.md)

## C · Extracting objects without expanding the whole frame

Span, decode and gather share an uncached storage stream. Span decodes every frame in the target ranges. Decode uses block fences to restrict the selection. Gather keeps that selection and extracts individual object values when the entire subject column is a verified consecutive run. Other frames receive checked full decoding. The [implementation](../iri-lanes-01/) also verifies frame checksums. Comparisons with plain and fence also change the stream interface and can change engine cache use.

| Case | Duration ratio | IDs first | IDs repeat | Owned first | Owned repeat | HTTP first | HTTP repeat | Slower | Max |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| types4 | gather/decode | 0.852 | 0.896 | 1.081 | 1.090 | 1.007 | 0.921 | 21/48 | 2.116 |
| feature7 | gather/decode | 0.731 | 0.708 | 0.745 | 0.766 | 0.766 | 0.752 | 0/48 | 0.937 |
| feature3 | gather/decode | 0.815 | 0.749 | 0.784 | 0.710 | 0.817 | 0.753 | 1/48 | 1.044 |
| sum | gather/decode | 0.798 | 0.805 | 0.909 | 0.904 | 0.892 | 0.831 | 7/48 | 1.367 |
| sum | span/plain | 0.781 | 0.803 | 0.714 | 0.814 | 0.775 | 0.865 | 1/48 | 1.073 |
| sum | decode/span | 1.034 | 1.116 | 1.001 | 0.968 | 0.976 | 0.949 | 24/48 | 2.019 |
| sum | gather/span | 0.826 | 0.898 | 0.910 | 0.875 | 0.871 | 0.789 | 5/48 | 1.463 |
| sum | gather/fence | 0.662 | 0.886 | 0.713 | 0.931 | 0.725 | 0.852 | 6/48 | 1.357 |
| sum | gather/plain | 0.645 | 0.721 | 0.650 | 0.712 | 0.675 | 0.682 | 2/48 | 1.207 |

### Separate CLI work counts

| Case | Method | Selected / considered | Reads | Payload bytes | Projected frames | Full rows decoded | Gathered / emitted |
|---|---|---:|---:|---:|---:|---:|---:|
| types4 | span | 3,443 / 3,443 | 220 | 2,428,449 | 0 | 881,408 | 0 / 44,000 |
| types4 | decode | 1,091 / 3,443 | 738 | 772,817 | 0 | 279,296 | 0 / 44,000 |
| types4 | gather | 1,091 / 3,443 | 738 | 772,817 | 1,089 | 512 | 43,872 / 44,000 |
| feature7 | span | 3,443 / 3,443 | 220 | 2,428,449 | 0 | 881,408 | 0 / 44,000 |
| feature7 | decode | 3,443 / 3,443 | 220 | 2,428,449 | 0 | 881,408 | 0 / 44,000 |
| feature7 | gather | 3,443 / 3,443 | 220 | 2,428,449 | 3,441 | 512 | 43,983 / 44,000 |
| feature3 | span | 3,445 / 3,445 | 218 | 2,429,847 | 0 | 881,920 | 0 / 66,000 |
| feature3 | decode | 3,445 / 3,445 | 218 | 2,429,847 | 0 | 881,920 | 0 / 66,000 |
| feature3 | gather | 3,445 / 3,445 | 218 | 2,429,847 | 3,443 | 512 | 65,969 / 66,000 |

On types4, pruning cut the requested payload while splitting the reads into more calls. The worst decode/span pair reached nearly three times the control duration. On feature7 and feature3, the diagnostic selected all considered frame visits. Each gather request fully decoded just two frames. The remainder used the selective path. A projected frame still incurs recognition and checksum work. The table counts logical frame visits and requested payload bytes. These counts are not physical device traffic. The two fully decoded frames per gather request represent fallback within an admitted stream.

[C request quantiles and resources](C/RESULTS.md) · [C comparisons](C/effects.tsv)

## A and B · What changed before combining the paths?

A changes the initial membership test or seed. The CLI ID filter consumed 880,080 input rows on each type query. The postings seeds produced 44,000 rows for types4 and 33,000 for types3. The full-mix postings/unset ratio was 0.052–0.086, while feature7 alone was 0.977–1.043. The same-binary default control is unset. Stock checks binary drift separately.

| Case | Duration ratio | IDs first | IDs repeat | Owned first | Owned repeat | HTTP first | HTTP repeat | Slower | Max |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| sum | unset/stock | 1.002 | 1.020 | 0.986 | 1.001 | 0.999 | 0.998 | 23/48 | 1.149 |
| sum | ids/unset | 0.177 | 0.163 | 0.178 | 0.186 | 0.187 | 0.157 | 0/48 | 0.274 |
| sum | postings/ids | 0.456 | 0.320 | 0.471 | 0.291 | 0.461 | 0.366 | 0/48 | 0.513 |
| sum | postings/unset | 0.081 | 0.052 | 0.084 | 0.054 | 0.086 | 0.057 | 0/48 | 0.100 |
| sum | ordered/postings | 1.230 | 1.190 | 1.181 | 1.175 | 1.176 | 1.130 | 48/48 | 1.413 |

B tests merge stepping with the ID membership policy fixed. Linear, galloping and checked all use the batch interface. The checked step verifies a predicted lower bound against its neighbors before accepting it. Against plain it also changes the traversal interface. Compare against linear and gallop to isolate the step choice.

| Case | Duration ratio | IDs first | IDs repeat | Owned first | Owned repeat | HTTP first | HTTP repeat | Slower | Max |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| sum | linear/plain | 0.950 | 0.903 | 0.969 | 0.933 | 0.854 | 0.897 | 8/48 | 1.128 |
| sum | gallop/plain | 0.949 | 0.932 | 0.946 | 0.918 | 0.870 | 0.894 | 9/48 | 1.249 |
| sum | checked/plain | 0.937 | 0.915 | 0.918 | 0.887 | 0.853 | 0.890 | 6/48 | 1.102 |
| sum | checked/linear | 0.986 | 1.013 | 0.947 | 0.951 | 1.000 | 0.992 | 20/48 | 1.302 |
| sum | checked/gallop | 0.987 | 0.982 | 0.970 | 0.966 | 0.981 | 0.995 | 16/48 | 1.343 |
| sum | fence-checked/fence-linear | 0.971 | 1.022 | 0.996 | 0.972 | 1.001 | 0.914 | 20/48 | 1.167 |
| sum | fence-checked/fence-gallop | 0.985 | 0.975 | 0.993 | 0.951 | 0.952 | 0.982 | 15/48 | 1.082 |

[A details](A/RESULTS.md) · [B details](B/RESULTS.md) · [B step by fence interactions](B/interactions.tsv)

## Absolute times and uncertainty

The following are interpolated median times in milliseconds. The paired ratios above use the original measurements.

| Panel | Case | Arm | IDs first | IDs repeat | Owned first | Owned repeat | HTTP first | HTTP repeat |
|---|---|---|---:|---:|---:|---:|---:|---:|
| C | feature7 | decode | 20.63 | 17.26 | 21.08 | 16.86 | 20.93 | 17.80 |
| C | feature7 | gather | 15.85 | 12.91 | 16.00 | 12.65 | 16.09 | 13.22 |
| D | types4 | ordered | 22.47 | 12.86 | 22.11 | 13.30 | 23.11 | 13.91 |
| D | types4 | postings | 13.69 | 9.03 | 13.69 | 9.54 | 13.87 | 9.71 |
| D | types4 | ordered-gather | 11.00 | 8.59 | 11.11 | 8.74 | 11.47 | 9.05 |
| D | types4 | postings-gather | 13.28 | 8.63 | 13.72 | 8.99 | 13.77 | 10.09 |

### What startup costs change

For this second view, sum the lifetimes of the three workers per block, including setup, readiness, both calls and teardown. QPS divides all 48 timed calls per API and arm by the summed lifetimes. Peak is the largest process RSS over those 24 workers. These serial rates describe the two-call process schedule. Neither the RSS nor the timing isolates the decoder.

**Panel C**

| API | Trial / control | Worker GM | Slower blocks | Trial QPS | Control QPS | Trial peak MiB | Control peak MiB |
|---|---|---:|---:|---:|---:|---:|---:|
| Rust IDs | gather/decode | 0.917 | 0/8 | 15.49 | 14.14 | 241.34 | 240.75 |
| Rust owned | gather/decode | 0.979 | 2/8 | 15.03 | 14.75 | 240.94 | 241.14 |
| HTTP | gather/decode | 0.941 | 0/8 | 14.34 | 13.49 | 243.44 | 243.31 |

**Panel D**

| API | Trial / control | Worker GM | Slower blocks | Trial QPS | Control QPS | Trial peak MiB | Control peak MiB |
|---|---|---:|---:|---:|---:|---:|---:|
| Rust IDs | ordered-gather/postings | 0.953 | 0/8 | 19.14 | 18.24 | 120.09 | 138.88 |
| Rust IDs | ordered-gather/postings-gather | 1.004 | 5/8 | 19.14 | 19.21 | 120.09 | 120.05 |
| Rust owned | ordered-gather/postings | 0.929 | 0/8 | 19.15 | 17.78 | 118.83 | 137.73 |
| Rust owned | ordered-gather/postings-gather | 0.988 | 4/8 | 19.15 | 18.89 | 118.83 | 119.86 |
| HTTP | ordered-gather/postings | 0.961 | 0/8 | 17.04 | 16.38 | 120.88 | 139.56 |
| HTTP | ordered-gather/postings-gather | 0.984 | 4/8 | 17.04 | 16.74 | 120.88 | 121.80 |

### Sensitivity to paired blocks

Each estimate below omits one mirrored pair at a time in a given API and pass. The last column spans 24 overlapping estimates. For types4 the ordered-gather comparison with ordinary postings remains below one under every omission. The corresponding range with gather requested on both sides reaches above one. It is a sensitivity check, without a confidence interpretation. With eight observations, nearest-rank P95 and P99 both equal the maximum.

| Panel | Query | Trial / control | Six GMs | Slower calls | Leave one pair out |
|---|---|---|---:|---:|---:|
| C | types4 | gather/decode | 0.852–1.090 | 21/48 | 0.809–1.174 |
| C | feature7 | gather/decode | 0.708–0.766 | 0/48 | 0.695–0.798 |
| C | feature3 | gather/decode | 0.710–0.817 | 1/48 | 0.687–0.840 |
| D | types4 | ordered/postings | 1.412–1.714 | 48/48 | 1.380–1.774 |
| D | types4 | ordered-checked/postings | 1.054–1.583 | 45/48 | 1.038–1.686 |
| D | types4 | ordered-gather/ordered | 0.482–0.663 | 0/48 | 0.450–0.685 |
| D | types4 | ordered-gather/postings | 0.763–0.954 | 7/48 | 0.741–0.977 |
| D | types4 | ordered-gather/postings-gather | 0.805–0.987 | 10/48 | 0.771–1.018 |
| D | sum | ordered-gather/postings-gather | 0.971–1.036 | 30/48 | 0.933–1.071 |

### Largest individual losses

Each row picks the largest ratio across the panel's single-case contrasts in the published direction. The extra time comes from that same comparison. Blocks start at zero. No outlier was excluded.

| Panel | Query | API | Pass | Block | Trial / control | Ratio | Extra ms |
|---|---|---|---|---:|---|---:|---:|
| A | types4 | Rust IDs | repeat | 4 | ordered/postings | 1.943 | 7.48 |
| B | feature3 | HTTP | first | 7 | fence-gallop/checked | 3.333 | 59.17 |
| C | types4 | Rust IDs | repeat | 7 | decode/span | 2.988 | 70.44 |
| D | types3 | HTTP | first | 7 | ordered-checked/postings-gather | 4.068 | 33.56 |

Panels A and B revisit [earlier observations](../iri-times-01/) with a changed build. D was motivated by that earlier study. None is an independent validation of a learned threshold. The timings cover four selected synthetic queries, one machine and serial execution. Route eligibility, plan changes and background activity can all affect the result. See [methods and replay](README.md) for the structure failure, evidence boundaries and links to separate correctness investigations.
