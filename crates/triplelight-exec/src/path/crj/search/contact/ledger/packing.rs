//! The larger distinct shore supplies rows. Its bag mass is at
//! least max(opened, columns). If that maximum requires w bits,
//! column mass is below 2^(65-w) by the checked product bound.
//! Hence w-1 head bits fit above every pending mass, even across
//! entry's global merge. The final bit fits above the pair count.
//! At w<=21, ten more bits of that count remain available to the
//! same ordinal's column. Its 32-bit cursor can now hold two w-bit
//! values, without another allocation or changing the group order.
//!
//! For two obligations a stronger representation uses positive
//! column weights. Let n be the number of columns. A deferred
//! packet of mass x and count c in 1..=n has rank n(x-c)+c.
//! Each distinct column contributes one count and a nonnegative
//! excess over unit weight. Only an empty packet has rank zero.
//! Since n is at most the distinct row count, rank <= n*x <= the
//! checked Cartesian bag bound.
//! This frees both halves of the count word, one for the row head
//! and one for the same ordinal's second column obligation.
use super::Credit;
use std::num::NonZeroU16;

const LOW: u32 = (1 << 21) - 1;
const EXTRA: u32 = ((1 << 10) - 1) << 21;
const HEAD: u32 = 1 << 31;

#[derive(Clone, Copy)]
pub(super) struct Packing {
    width: u32,
    radix: Option<NonZeroU16>,
}

impl Packing {
    pub(super) fn select(opened: usize, columns: usize, extend: bool) -> Option<Self> {
        let bits = usize::BITS - opened.max(columns).leading_zeros();
        (bits <= if extend { 21 } else { 16 }).then_some(Self {
            width: bits.max(16),
            radix: None,
        })
    }

    pub(super) fn paired(opened: usize, columns: usize) -> Option<Self> {
        let mut layout = Self::select(opened, columns, true)?;
        if layout.width == 16 {
            layout.radix = NonZeroU16::new(columns as u16);
        }
        Some(layout)
    }

    pub(super) fn two(self) -> bool {
        self.radix.is_some()
    }

    /// Every paid column contributes n(w-1)+1, independent of
    /// earlier credits. The row owner can write these directly
    /// alongside the live head and a second deferred ordinal.
    pub(super) fn deposit(self, row: &mut Credit, weight: u64) -> Option<()> {
        let Some(radix) = self.radix else {
            return row.add(weight);
        };
        let adjusted = weight.checked_sub(1)?;
        let step = adjusted
            .checked_mul(u64::from(radix.get()))?
            .checked_add(1)?;
        row.mass = row.mass.checked_add(step)?;
        Some(())
    }

    pub(super) fn width(self) -> u32 {
        self.width
    }

    fn mask(self) -> u32 {
        (1 << self.width) - 1
    }

    /// Only the row owner updates its due list. The unrelated column
    /// stored at this ordinal can be active, suspended, or closed.
    pub(super) fn replace(self, row: &mut Credit, head: u32) -> u32 {
        debug_assert!(head <= self.mask());
        if self.width == 16 {
            return u32::from(row.link_due(head as u16));
        }
        let shift = 65 - self.width;
        let old = (row.mass >> shift) as u32 * 2 + (row.pairs >> 31);
        row.mass = (row.mass & ((1u64 << shift) - 1)) | (u64::from(head >> 1) << shift);
        row.pairs = (row.pairs & !HEAD) | ((head & 1) << 31);
        old
    }

    /// Work on a detached copy at entry. The row's extension bits
    /// must remain live in the ledger until column i finishes.
    pub(super) fn enter(self, row: &mut Credit) -> (Credit, u32) {
        let head = self.replace(row, 0);
        let mut copy = row.clone();
        if self.width > 16 {
            copy.pairs &= LOW;
        } else if let Some(radix) = self.radix {
            let n = u64::from(radix.get());
            if copy.mass <= n {
                // Empty or all unit columns. Avoid division entirely.
                copy.pairs = copy.mass as u32;
            } else {
                let rank = copy.mass - 1;
                let count = rank % n + 1;
                copy.pairs = count as u32;
                copy.mass = rank / n + count;
            }
        }
        (copy, head)
    }

    /// Rewire only the first field during stable list sorting.
    /// Both the group and any later obligation stay in place.
    pub(super) fn relink(self, word: &mut u32, next: u32) {
        debug_assert!(next <= self.mask());
        *word = (*word & !self.mask()) | next;
    }

    pub(super) fn following(self, at: &Credit) -> Option<u32> {
        if !self.two() {
            return None;
        }
        (at.pairs & 0xffff).checked_sub(1)
    }

    /// Supply all three fields at each transition. An absent ordinal
    /// clears the extension even after the corresponding row expired.
    pub(super) fn store(
        self,
        word: &mut u32,
        at: &mut Credit,
        low: u32,
        high: u32,
        following: Option<u32>,
    ) {
        self.write(word, at, low, high);
        if self.two() {
            let extra = following.map_or(0, |k| k + 1);
            debug_assert!(extra <= self.mask());
            at.pairs = (at.pairs & !0xffff) | extra;
        } else {
            debug_assert!(following.is_none());
        }
    }

    pub(super) fn correction(self) -> usize {
        self.mask() as usize
    }

    pub(super) fn read(self, word: u32, at: &Credit) -> (u32, u32) {
        let high = (at.pairs & EXTRA) >> 21;
        let data = u64::from(word) | (u64::from(high) << 32);
        (
            word & self.mask(),
            (data >> self.width) as u32 & self.mask(),
        )
    }

    fn write(self, word: &mut u32, at: &mut Credit, low: u32, high: u32) {
        debug_assert!(low.max(high) <= self.mask());
        *word = low | (high << self.width);
        if self.width > 16 {
            let extra = high >> (32 - self.width);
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
    fn extra_deadlines_never_truncate_a_larger_opening() {
        for bits in 1..=23 {
            let pivot = 1usize << bits;
            for n in [pivot - 1, pivot, pivot + 1] {
                let w = (usize::BITS - n.leading_zeros()).max(16);
                for (a, b) in [(n, 1), (1, n), (n, n)] {
                    let strategy = Packing::paired(a, b);
                    assert_eq!(strategy.map(Packing::width), (w <= 21).then_some(w));
                    assert_eq!(strategy.is_some_and(Packing::two), n < 65536);
                }
            }
        }
    }

    #[test]
    fn every_second_ordinal_survives_relink_at_the_largest_packet_rank() {
        let n = u32::from(u16::MAX);
        let p = Packing::paired(n as usize, n as usize).unwrap();
        let mass = u64::MAX / u64::from(n);
        let mut full = Credit::default();
        for _ in 1..n {
            p.deposit(&mut full, 1).unwrap();
        }
        p.deposit(&mut full, mass - u64::from(n) + 1).unwrap();
        let peak = u64::MAX - u64::from(n) * u64::from(n - 1);
        assert_eq!(full.mass, peak);
        assert!(p.deposit(&mut full, u64::MAX).is_none());
        for k in 0..=n {
            let mut row = full.clone();
            row.order = !k;
            let mut word = 0;
            let link = n - k;
            let group = (k * 257 + 11) & n;
            let second = k.checked_sub(1);
            assert_eq!(p.replace(&mut row, k), 0);
            p.store(&mut word, &mut row, link, group, second);
            assert_eq!(p.read(word, &row), (link, group));
            assert_eq!(p.following(&row), second);
            p.relink(&mut word, k);
            let (scalar, head) = p.enter(&mut row);
            assert_eq!(
                (scalar.mass, scalar.pairs, scalar.order, head),
                (mass, n, !k, k)
            );
            assert_eq!(p.read(word, &row), (k, group));
            assert_eq!(p.following(&row), second);
            p.store(&mut word, &mut row, n, 0, None);
            assert_eq!(p.following(&row), None);
            assert_eq!((row.mass, row.pairs, row.order), (peak, 0, !k));
        }
    }

    #[test]
    fn every_radix_accepts_the_maximum_mass_with_a_live_second_link() {
        for n in 1..=u16::MAX {
            let p = Packing::paired(n as usize, n as usize).unwrap();
            let mass = u64::MAX / u64::from(n);
            let mut row = Credit::default();
            let mut word = 0;
            p.store(&mut word, &mut row, 0, 0, Some(u32::from(n) - 1));
            let (blank, _) = p.enter(&mut row);
            assert_eq!((blank.mass, blank.pairs), (0, 0));
            let count: u32 = if n == 1 { 1 } else { 2 };
            p.deposit(&mut row, mass - u64::from(n - 1)).unwrap();
            if n > 1 {
                p.deposit(&mut row, 1).unwrap();
            }
            let (scalar, _) = p.enter(&mut row);
            assert_eq!(
                (scalar.mass, scalar.pairs),
                (mass - u64::from(n) + u64::from(count), count)
            );
            if n == 1 {
                assert_eq!(row.mass, u64::MAX);
                assert!(p.deposit(&mut row, 1).is_none());
            }
            assert_eq!(p.following(&row), Some(u32::from(n) - 1));
        }
    }

    #[test]
    fn every_ordinal_roundtrips_in_each_field_even_when_row_and_column_coincide() {
        for w in 16..=21 {
            let p = Packing {
                width: w,
                radix: None,
            };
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
            let p = Packing {
                width: w,
                radix: None,
            };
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
