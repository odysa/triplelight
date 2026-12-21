//! Recognize each supported placement with scalar state. Neither the
//! pivot positions nor any rank permutation are stored in the archive.
use super::{guard, Synthesis};
use std::io;

#[derive(Clone, Copy, Default, PartialEq, Eq, PartialOrd, Ord, Debug)]
pub(in crate::adaptive) enum Layout {
    #[default]
    Ascending,
    Cyclic,
    Expanded,
}

/// End positions are absolute physical slots. Three and Four refer to
/// maximal ranges of consecutive logical ranks before any clipping.
#[derive(Clone, Copy)]
pub(super) enum Cut {
    Sorted,
    Pivot(usize),
    Three(usize, usize),
    Four(usize, usize),
}

impl Cut {
    fn layout(self) -> Layout {
        match self {
            Self::Sorted => Layout::Ascending,
            Self::Pivot(_) => Layout::Cyclic,
            Self::Three(..) | Self::Four(..) => Layout::Expanded,
        }
    }

    /// Piece zero is always the first physical slot. The rest of
    /// the initial increasing stretch, if any, is piece one.
    pub(super) fn delivery(self) -> [u8; 4] {
        match self {
            Self::Sorted => [0, 1, 2, 3],
            Self::Pivot(_) => [2, 0, 1, 3],
            Self::Three(..) => [3, 2, 0, 1],
            Self::Four(..) => [2, 0, 3, 1],
        }
    }

    fn restore(self, origin: usize, values: &mut [u8]) -> usize {
        match self {
            Self::Sorted => 0,
            Self::Pivot(a) => {
                values.rotate_left(a - origin);
                values.len()
            }
            Self::Three(a, b) => {
                let suffix = values.len() - (b - origin);
                values.rotate_left(b - origin);
                values[suffix..].rotate_left(a - origin);
                values.len() + b - origin
            }
            Self::Four(a, b) => {
                let mut moved = 0;
                if b > a {
                    values[..b - origin].rotate_left(a - origin);
                    moved += b - origin;
                }
                if a > origin + 1 {
                    let rest = &mut values[b - a + 1..];
                    rest.rotate_left(a - origin - 1);
                    moved += rest.len();
                }
                moved
            }
        }
    }
}

#[derive(Default)]
pub(super) struct Sequence {
    first: Option<u64>,
    second: Option<u64>,
    previous: u64,
    drop: Option<(usize, u64)>,
    higher: Option<usize>,
    third: Option<usize>,
    seen: Layout,
}

impl Sequence {
    fn step(&mut self, i: usize, x: u64) -> io::Result<usize> {
        let Some(u) = self.first else {
            self.first = Some(x);
            self.second = None;
            self.drop = None;
            self.higher = None;
            self.third = None;
            return Ok(0);
        };
        guard(x != self.previous && x != u)?;
        if x < self.previous {
            if let Some((_, min)) = self.drop {
                guard(self.third.is_none() && self.previous < u && x < min)?;
                self.third = Some(i);
            } else {
                self.drop = Some((i, x));
            }
        }
        let Some((_, min)) = self.drop else {
            self.second.get_or_insert(x);
            return Ok(1);
        };
        if self.third.is_some() {
            guard(x < min)?;
            return Ok(3);
        }
        if x > u {
            self.higher.get_or_insert(i);
            Ok(3)
        } else {
            Ok(2)
        }
    }

    fn close(&mut self) -> io::Result<Cut> {
        self.first = None;
        let Some((a, _)) = self.drop else {
            return Ok(Cut::Sorted);
        };
        if let Some(b) = self.third {
            return Ok(Cut::Three(a, b));
        }
        if let Some(b) = self.higher {
            // Only the first slot can precede the high piece. Its
            // remaining values must exceed the last physical label.
            guard(self.second.is_none_or(|x| x > self.previous))?;
            return Ok(Cut::Four(a, b));
        }
        Ok(Cut::Pivot(a))
    }

    pub(super) fn push(&mut self, i: usize, x: u64, end: bool) -> io::Result<(bool, usize, Cut)> {
        let fresh = i == 0 || x < self.previous;
        let piece = self.step(i, x)?;
        self.previous = x;
        let cut = if end { self.close()? } else { Cut::Sorted };
        self.seen = self.seen.max(cut.layout());
        Ok((fresh, piece, cut))
    }

    pub(super) fn finish(self, layout: Layout) -> io::Result<()> {
        guard(self.first.is_none() && self.seen == layout)
    }
}

/// Sorted-rank consumers explicitly pay for inverting the stored
/// placement. No temporary permutation or copy of the ranks is needed.
pub(in crate::adaptive) struct SlotRanks {
    owner: usize,
    values: Vec<u8>,
    layout: Layout,
}

impl SlotRanks {
    pub(super) fn new(owner: usize, values: Vec<u8>, layout: Layout) -> Self {
        Self {
            owner,
            values,
            layout,
        }
    }

    /// The inverse and direct readers consume the same validated
    /// run ends. Check both orientation and length before materializing.
    pub(in crate::adaptive) fn ordered(
        mut self,
        major: usize,
        ends: impl ExactSizeIterator<Item = bool>,
        marked: bool,
        usage: &mut Synthesis,
    ) -> io::Result<Vec<u8>> {
        let n = self.values.len();
        guard(self.owner == major && ends.len() == n)?;
        if self.layout != Layout::Ascending {
            let mut first = 0;
            let mut order = Sequence::default();
            let mut moved = 0;
            for (i, end) in ends.enumerate() {
                let x = u64::from(self.values[i]);
                let (_, _, cut) = order.push(i, x, end)?;
                if end {
                    moved += cut.restore(first, &mut self.values[first..=i]);
                    first = i + 1;
                }
            }
            order.finish(self.layout)?;
            usage.restore_order(n, marked, moved);
        }
        Ok(self.values)
    }
}

#[cfg(test)]
mod shape_tests {
    use super::{Cut, Layout, Sequence};

    fn accepted(row: &[u8]) -> Option<(Layout, Cut)> {
        let mut order = Sequence::default();
        let mut outcome = Cut::Sorted;
        let mut slots: [Vec<usize>; 4] = Default::default();
        for (i, &x) in row.iter().enumerate() {
            let (fresh, piece, cut) = order.push(i, u64::from(x), i + 1 == row.len()).ok()?;
            assert_eq!(fresh, i == 0 || x < row[i - 1]);
            slots[piece].push(i);
            outcome = cut;
        }
        let layout = outcome.layout();
        order.finish(layout).ok()?;
        let sorted: Vec<_> = outcome
            .delivery()
            .into_iter()
            .flat_map(|x| slots[usize::from(x)].iter().map(|&i| row[i]))
            .collect();
        assert!(sorted.windows(2).all(|x| x[0] < x[1]), "{row:?}");
        let mut copy = row.to_vec();
        outcome.restore(0, &mut copy);
        assert_eq!(sorted, copy);
        Some((layout, outcome))
    }
    fn rec(row: &mut [u8], at: usize, accepted_count: &mut usize) {
        if at == row.len() {
            let result = accepted(row);
            let last = row.len() - 1;
            let mut expected = row.to_vec();
            expected.sort_unstable();
            let (u, v) = (usize::from(row[0]), usize::from(row[last]));
            let layout = if u == 0 && v == last {
                Layout::Ascending
            } else if u == v + 1 {
                expected.rotate_left(u);
                Layout::Cyclic
            } else if u > v {
                expected = [&expected[u..], &expected[v + 1..u], &expected[..=v]].concat();
                Layout::Expanded
            } else {
                expected = [
                    &expected[u..=u],
                    &expected[v + 1..],
                    &expected[..u],
                    &expected[u + 1..=v],
                ]
                .concat();
                Layout::Expanded
            };
            assert_eq!(result.map(|r| r.0), (expected == row).then_some(layout));
            *accepted_count += usize::from(result.is_some());
            return;
        }
        for other in at..row.len() {
            row.swap(at, other);
            rec(row, at + 1, accepted_count);
            row.swap(at, other);
        }
    }
    #[test]
    fn canonical_grammar() {
        for d in 2..=8 {
            let mut total = 0;
            rec(&mut (0..d).collect::<Vec<u8>>(), 0, &mut total);
            assert_eq!(total, usize::from(d * (d - 1)));
        }
        for n in 2..=6 {
            for mut x in 0..4usize.pow(n) {
                let row: Vec<_> = (0..n)
                    .map(|_| {
                        let z = (x % 4) as u8;
                        x /= 4;
                        z
                    })
                    .collect();
                let mut copy = row.clone();
                copy.sort_unstable();
                copy.dedup();
                if row.len() != copy.len() {
                    assert!(accepted(&row).is_none(), "{row:?}");
                }
            }
        }
    }
}
