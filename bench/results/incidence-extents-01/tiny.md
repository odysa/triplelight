# Synthetic control storage accounting

The six-file fixture was retained, reopened and scanned.

One logical order has 218 triples (5,232 raw ID bytes). Six traversals emit 1,308 records (31,392 bytes) in either layout. These are logical stream volumes, independent of compression and disk traffic.

| V5 order | File bytes | Included metadata | Block payload | Bytes/triple | Earlier file match |
|---|---:|---:|---:|---:|---|
| SPO | 2,246 | 92 | 2,154 | 10.302752 | Length and SHA-256 |
| SOP | 2,246 | 92 | 2,154 | 10.302752 | New extent |
| PSO | 855 | 92 | 763 | 3.922018 | Length and SHA-256 |
| POS | 855 | 92 | 763 | 3.922018 | Length and SHA-256 |
| OSP | 2,246 | 92 | 2,154 | 10.302752 | Length and SHA-256 |
| OPS | 2,246 | 92 | 2,154 | 10.302752 | New extent |

| Layout | Numeric bytes | Bytes/triple | Numeric ÷ SEG | SEG saves | With dictionary once | Bytes/triple with dictionary |
|---|---:|---:|---:|---:|---:|---:|
| SEG | 4,192 | 19.229358 | 1.000000× | 0.000% | 5,720 | 26.238532 |
| V5 PSO and POS | 1,710 | 7.844037 | 0.407920× | -145.146% | 3,238 | 14.853211 |
| V5 four orders | 6,202 | 28.449541 | 1.479485× | 32.409% | 7,730 | 35.458716 |
| V5 six orders | 10,694 | 49.055046 | 2.551050× | 60.800% | 12,222 | 56.064220 |

The 6,502-byte numeric difference splits into -2,482 bytes between the predicate-first pair and SEG, 4,492 for SPO and OSP, and 4,492 for SOP and OPS. The last pair increases the four-index extent by 72.428%. Here SEG is larger than the two predicate-first files.

The six compressed files total 2.043960× one uncompressed order. Each has 1 blocks. V5 headers, directories and footers account for 552 bytes across six files. Even excluding every such byte on V5 alone, the payload minus complete SEG is 5,950 bytes. This subtraction diagnoses the source of the difference. The remaining payload alone cannot serve as an index.

Adding the 1,528-byte dictionary once to each side gives a six-order reduction of 53.199%. Wrappers are separate. Including the 170-byte four-order manifest or 232-byte six-order manifest yields 7,900 and 12,454 bytes respectively. The six-order total with wrapper is arithmetic on verified lengths.

The native input and readback receipts agree with all six registered stream digests. The four historical file digests and four-order manifest digest also agree. These are checks of commitments. Rechecking compressed payloads requires reconstruction.

Acquisition seal `c693d1c2b5ef624cf2e8d8f04fe91837b32f5867c506686198fe11d307cbee1b`

Worker SHA-256 `b66f681d76b719a0218f459e22bbee6d10283d0e595dc9bc42fb6118ae853e30`
