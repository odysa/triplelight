//! The larger distinct shore supplies rows. Its bag mass is at
//! least max(opened, columns). If that maximum requires w bits,
//! column mass is below 2^(65-w) by the checked product bound.
//! Hence w-1 head bits fit above every pending mass, even across
//! entry's global merge. The final bit fits above the pair count.
//! At w<=21, ten more bits of that count remain available to the
//! same ordinal's column. Its 32-bit cursor can now hold two w-bit
//! values, without another allocation or changing the group order.
use super::Credit;

const LOW: u32 = (1 << 21) - 1;
const EXTRA: u32 = ((1 << 10) - 1) << 21;
const HEAD: u32 = 1 << 31;

#[derive(Clone, Copy)]
pub(in super::super) struct Packing(u32);

impl Packing {
    pub(in super::super) fn select(opened: usize, columns: usize, extend: bool) -> Option<Self> {
        let bits = usize::BITS - opened.max(columns).leading_zeros();
        (bits <= if extend { 21 } else { 16 }).then_some(Self(bits.max(16)))
    }

    pub(in super::super) fn width(self) -> u32 {
        self.0
    }

    fn mask(self) -> u32 {
        (1 << self.0) - 1
    }

    /// Only the row owner updates its due list. The unrelated column
    /// stored at this ordinal can be active, suspended, or closed.
    pub(in super::super) fn replace(self, row: &mut Credit, head: u32) -> u32 {
        debug_assert!(head <= self.mask());
        if self.0 == 16 {
            return u32::from(row.link_due(head as u16));
        }
        let shift = 65 - self.0;
        let old = (row.mass >> shift) as u32 * 2 + (row.pairs >> 31);
        row.mass = (row.mass & ((1u64 << shift) - 1)) | (u64::from(head >> 1) << shift);
        row.pairs = (row.pairs & !HEAD) | ((head & 1) << 31);
        old
    }

    /// Work on a detached copy at entry. The row's extension bits
    /// must remain live in the ledger until column i finishes.
    pub(in super::super) fn enter(self, row: &mut Credit) -> (Credit, u32) {
        let head = self.replace(row, 0);
        let mut copy = row.clone();
        if self.0 > 16 {
            copy.pairs &= LOW;
        }
        (copy, head)
    }

    pub(in super::super) fn read(self, word: u32, at: &Credit) -> (u32, u32) {
        let high = (at.pairs & EXTRA) >> 21;
        let data = u64::from(word) | (u64::from(high) << 32);
        (word & self.mask(), (data >> self.0) as u32 & self.mask())
    }

    pub(in super::super) fn write(self, word: &mut u32, at: &mut Credit, low: u32, high: u32) {
        debug_assert!(low.max(high) <= self.mask());
        *word = low | (high << self.0);
        if self.0 > 16 {
            let extra = high >> (32 - self.0);
            at.pairs = (at.pairs & !EXTRA) | (extra << 21);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn widths_follow_both_openings_and_column_boundaries() {
        for bits in 16..=24 {
            let first = 1usize << (bits - 1);
            for n in [first - 1, first, first + 1, 2 * first - 1, 2 * first] {
                let width = (usize::BITS - n.leading_zeros()).max(16);
                for (r, c) in [(n, 1), (1, n), (n, n)] {
                    for extended in [false, true] {
                        assert_eq!(
                            Packing::select(r, c, extended).map(Packing::width),
                            (width <= if extended { 21 } else { 16 }).then_some(width)
                        );
                    }
                }
            }
        }
    }

    #[test]
    fn every_ordinal_roundtrips_in_each_field_even_when_row_and_column_coincide() {
        for w in 16..=21 {
            let p = Packing(w);
            let last = (1u32 << w) - 1;
            let mass = if w == 16 {
                u64::MAX
            } else {
                (1u64 << (65 - w)) - 1
            };
            for x in 0..=last {
                // An odd multiplier permutes all width-bit values.
                let high = (x * 257 + 15) & last;
                let head = last - x;
                let mut row = Credit {
                    mass,
                    pairs: x,
                    order: !x,
                };
                let mut word = 0;
                assert_eq!(p.replace(&mut row, head), 0);
                p.write(&mut word, &mut row, x, high);
                assert_eq!(p.read(word, &row), (x, high));
                assert_eq!(p.replace(&mut row, x), head);
                assert_eq!(p.read(word, &row), (x, high));
                let (scalar, link) = p.enter(&mut row);
                assert_eq!(
                    (scalar.mass, scalar.pairs, scalar.order, link),
                    (mass, x, !x, x)
                );
                assert_eq!(p.read(word, &row), (x, high));
                // Clearing an expired tentative must clear all of its
                // high extension bits even after this row was served.
                p.write(&mut word, &mut row, last, 0);
                assert_eq!(p.read(word, &row), (last, 0));
                assert_eq!((row.mass, row.pairs, row.order), (mass, x, !x));
            }
        }
    }

    #[test]
    fn low_fields_can_fill_simultaneously_without_carrying_into_live_links() {
        for w in 16..=21 {
            let p = Packing(w);
            let n = (1u32 << w) - 1;
            let top = if w == 16 {
                u64::MAX
            } else {
                (1u64 << (65 - w)) - 1
            };
            let mut row = Credit::default();
            let mut word = 0;
            p.replace(&mut row, n);
            p.write(&mut word, &mut row, n, n);
            // Stress the entire representable sum range. The real
            // product cap can make the final few values unreachable.
            row.add(top - u64::from(n) + 1).unwrap();
            row.merge(&Credit {
                mass: u64::from(n - 1),
                pairs: n - 1,
                order: 0,
            })
            .unwrap();
            assert_eq!(p.read(word, &row), (n, n));
            let (mut scalar, head) = p.enter(&mut row);
            assert_eq!(head, n);
            assert_eq!((scalar.mass, scalar.pairs), (top, n));
            scalar.withdraw(1).unwrap();
            assert_eq!((scalar.mass, scalar.pairs), (top - 1, n - 1));
            assert_eq!(p.read(word, &row), (n, n));
        }
    }
}
