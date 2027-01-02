# One representation for scans and point lookups

The isolated D reader shares the base ordering across predicates.
[Certified admission](../reverse-cap-01/method.md) adds a bounded directory
of subject postings for selected (predicate, object) keys. POS and OPS
share the same posting. The directory, not a SPARQL plan, is the unit of
admission. D-nibble is opt-in in the relation trial. It uses a new wire
magic, no new persistent metadata per block, and the same 256-subject
blocks as D-lists. The admission guarantee requires the certify command.

~~~text
D-lists     first, last, offset -> 0 / 1 / 2 / 4 / 8 bytes per interior value
D-nibble    first, last, offset -> 0 to 16 nibbles per interior value
           directory prices   -> count stored bytes once
           full scan charges  -> include overlapping reads
~~~

## Layout and rank access

For a block of n strictly increasing u64 subjects, let a and z be the
endpoints. Its slack is z − a − (n − 1). Interior position i stores
s[i] − a − i, a nondecreasing value between zero and slack. The endpoints
already identify the required bit length b of slack (zero for zero).
Round up to k = ceil(b / 4) nibbles. The wire cost is 24 header bytes
plus ceil(max(n − 2, 0) × k / 2) bytes. A dense block has no payload.
Reading the input checks exact offsets, canonical zero padding in a final
half byte, monotonicity, and the upper slack bound. Adding the position
back therefore produces strictly increasing subjects with no overflow.

The purpose of rounding to four bits is to limit unaligned random reads.
An interior cell starts at bit 4k(i − 1). For even k the start is aligned.
For odd k it starts at bit zero or four within its first byte. Its width
is 4 modulo 8, so **either** alignment touches exactly ceil(b / 8)
bytes. In the 12-bit case two adjacent cells occupy three bytes and
each point read uses exactly two. No guard byte follows the block.
This is a use of frame-of-reference packing and rank subtraction. No
novelty claim is made for either technique.

## Two different cost statements

1. **For identical selected keys and block boundaries**, the auxiliary
   image is no larger than D-lists. Each interior value touches at most
   the old rounded byte width. The same fence comparisons, lower-bound
   probes, count fields and stopping points occur because the decoded
   values are identical. By summing charges, the nominal reader bytes of
   a range, seek, count or early-stopped scan cannot increase for the
   same request and stopping rule. Unselected keys route to the same
   base under the identical-directory assumption. This statement does
   not compare directories admitted under different thresholds.
2. **Within D-nibble certify**, directory admission keeps the existing
   3/2 bound for complete scans of protected runs relative to reading
   their own posting without directory lookup. For t interior cells
   and odd k, floor(t / 2) bytes are read twice. Hence the reference
   charge is wire size minus the 40-byte entry plus eight count bytes
   plus the sum of these overlaps. This is what the builder compares
   with the measured shared-prefix lower bound and directory charges.
   The old fixed-point argument applies because the nominal posting
   price is constant during admission and lookup cost is nondecreasing.
   Capacity is charged only the actual wire size including the 48-byte
   frame. All four protected keys in each sample were forced even with
   free lookup. The one-byte-under trial checks refusal at 1M.

The 3/2 claim excludes partial scans, seeks and counts. The first
statement compares those operations with D-lists, not an ideal index.
Neither bound is a guarantee for physical disk blocks, wall time, cache
lines or general SPARQL. Changing format could change the set selected
by a budgeted heuristic. Paired reader comparisons use equal key sets. The wider 1M trial compares admission only.
