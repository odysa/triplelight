# WDBench derived-55-v1 storage accounting

The six files were written and read back one at a time. Their sum is a serial extent total.

One logical order has 1,253,567,798 triples (30,085,627,152 raw ID bytes). Six traversals emit 7,521,406,788 records (180,513,762,912 bytes) in either layout. These are logical stream volumes, independent of compression and disk traffic.

| V5 order | File bytes | Included metadata | Block payload | Bytes/triple | Earlier file match |
|---|---:|---:|---:|---:|---|
| SPO | 7,716,328,826 | 176,283,056 | 7,540,045,770 | 6.155494 | Length and SHA-256 |
| SOP | 7,719,363,520 | 176,283,056 | 7,543,080,464 | 6.157915 | New extent |
| PSO | 5,695,211,725 | 176,283,056 | 5,518,928,669 | 4.543202 | Length and SHA-256 |
| POS | 4,723,253,938 | 176,283,056 | 4,546,970,882 | 3.767849 | Length and SHA-256 |
| OSP | 5,230,626,183 | 176,283,056 | 5,054,343,127 | 4.172591 | Length and SHA-256 |
| OPS | 4,999,795,335 | 176,283,056 | 4,823,512,279 | 3.988452 | New extent |

| Layout | Numeric bytes | Bytes/triple | Numeric ÷ SEG | SEG saves | With dictionary once | Bytes/triple with dictionary |
|---|---:|---:|---:|---:|---:|---:|
| SEG | 8,004,449,712 | 6.385335 | 1.000000× | 0.000% | 11,090,626,964 | 8.847249 |
| V5 PSO and POS | 10,418,465,663 | 8.311051 | 1.301584× | 23.171% | 13,504,642,915 | 10.772966 |
| V5 four orders | 23,365,420,672 | 18.639136 | 2.919054× | 65.742% | 26,451,597,924 | 21.101051 |
| V5 six orders | 36,084,579,527 | 28.785503 | 4.508065× | 77.818% | 39,170,756,779 | 31.247418 |

The 28,080,129,815-byte numeric difference splits into 2,414,015,951 bytes between the predicate-first pair and SEG, 12,946,955,009 for SPO and OSP, and 12,719,158,855 for SOP and OPS. The last pair increases the four-index extent by 54.436%. Storing the four orders beyond PSO and POS accounts for 91.403% of the six-file gap.

The six compressed files total 1.199396× one uncompressed order. Each has 4,896,750 blocks. V5 headers, directories and footers account for 1,057,698,336 bytes across six files. Even excluding every such byte on V5 alone, the payload minus complete SEG is 27,022,431,479 bytes. This subtraction diagnoses the source of the difference. The remaining payload alone cannot serve as an index.

Adding the 3,086,177,252-byte dictionary once to each side gives a six-order reduction of 71.686%. Wrappers are separate. Including the 170-byte four-order manifest or 232-byte six-order manifest yields 26,451,598,094 and 39,170,757,011 bytes respectively. The six-order total with wrapper is arithmetic on verified lengths.

The native input and readback receipts agree with all six registered stream digests. The four historical file digests and four-order manifest digest also agree. These are checks of commitments. Rechecking compressed payloads requires reconstruction.

Acquisition seal `5e199268fae2a95c01bff5812ef5aeb511de29150c75630ead4f5466c89c9357`

Worker SHA-256 `b66f681d76b719a0218f459e22bbee6d10283d0e595dc9bc42fb6118ae853e30`
