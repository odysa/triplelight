# Incidence router diagnostics

These fixed controls use revision `f13a69a4b37da3cae21358f5e0046c8c9168565c`.
One worker ran on a shared host. The observer counts memory addresses of
metered packed-data reads. The counts cannot identify hardware misses or
latency. Protocol, costs and proof are in
[the grammar specification](../../../../../../../docs/unified-radical.md#a-bounded-crossing-between-head-and-posting-slots).

| Ledger | Graphs | Images | Ordered scans | Address and answer probes |
| --- | ---: | ---: | ---: | ---: |
| [Small](small.jsonl) | 8 | 16 | 96 | 61,540 |
| [Panel](panel.jsonl) | 10 | 20 | 120 | 81,920 |
| [Large](large.jsonl) | 1 | 2 | 2 | 8,192 |

All probes passed. The panel repeats the eight million-row synthetic
inputs and both real training inputs. For each, compare the sum across
requests in the grid layout to the reverse layout for the same operation.
The median ratio over the ten graphs was 0.373 for wire pages in SPO seeks
and 1.754 in POS seeks. For wire lines it was 0.526 and 1.626. The live
address model gave 0.326 and 1.662 for pages, 0.513 and 1.587 for lines.
The direction of all four comparisons held on every graph in that panel.
Grid images grew by 4.8% to 22.8%, with median factor 1.165. The full SPO
scan read more logical bytes in all ten cases. For the 1,600-row graphs
the grid never saved any wire pages on either SPO or POS.

## Ten million triples

The sorted input digest was
`6b78433760f3a1c8aa79f958fe34fc5f1925a1bfa1629299a4f57c17e5c56a8d`.
The ordinary streamed image exactly matched the archived monolithic
runs-reverse SHA-256
`a81c1a01f0750dabdf7e58e7d24bcfbf30913609897626b914995ef6b577287c`.
The grid image digest was
`fccf1b39ddefb13627cb6817db838e51fd1732fabf2830296cb3d3a69da5263c`.
The separate census confirmed 8,094,746 tokens, 530,218 provisional
heads, 530,219 final heads, 489 extensions and 489 patched slots.
Both builds used 124 sorted runs and exactly 194,273,904 temporary
bytes. The existing 240,000,000-byte input remained additional.

| Quantity | Reverse | Grid |
| --- | ---: | ---: |
| Index bytes without dictionary | 42,515,517 | 48,160,197 |
| Build process peak RSS bytes | 86,638,592 | 98,484,224 |
| Census peak RSS bytes | 2,981,888 | 2,981,888 |
| Separate readback and oracle peak RSS bytes | 594,477,056 | 596,541,440 |
| Complete SPO logical bytes | 9,844,353,112 | 14,464,975,960 |
| 512 SPO seeks, wire pages | 165,927 | 76,137 |
| 512 SPO seeks, wire lines | 255,128 | 195,230 |
| 512 SPO seeks, logical bytes | 7,788,888 | 10,958,024 |
| 512 POS seeks, wire pages | 28,922 | 41,794 |
| 512 POS seeks, wire lines | 58,326 | 103,964 |
| 512 POS seeks, logical bytes | 1,689,080 | 4,334,256 |

Each operation starts with an empty address set. A repeated address across
two operations counts twice. Even a single slot-to-label operation shows
why the metric matters. The grid reduces its total wire pages from 21,108
to 15,457 while increasing wire lines from 28,227 to 31,558. A complete
subject-side seek amortizes some extra lines across multiple local
accesses in the same row block. No general speedup follows from this.
Keep the original reverse layout available for posting-heavy operations.

From `bench/vldb/unified/radical`, verify the ledgers without rebuilding.

```sh
python3 -B study/fixtures/locality.py results/spans/routing/small.jsonl --baseline results/spans/small-periodic.jsonl
python3 -B study/fixtures/locality.py results/spans/routing/panel.jsonl --baseline results/spans/periodic.jsonl
python3 -B study/fixtures/locality.py results/spans/routing/large.jsonl
```

The last command also accepts `--rows` and `--image` to rehash the
sorted SPO dump and archived monolithic build when present.
