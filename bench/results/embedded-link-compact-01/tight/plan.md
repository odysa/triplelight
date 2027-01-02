Repeat the same three rotations at 256 KiB using TL_TIGHT_LEAVES=1.
Compare the normal 4,096 full-width entries (96 KiB exceeds one-eighth
admission), 1,024 full-width entries (24 KiB), and 2,048 packed entries
(24 KiB). Check actual reservations and retain all timeouts. Other arms
using TL_LINK_MEMO can also observe the slot setting. Compare small
and packed to hold that setting fixed. This is manual policy selection.
