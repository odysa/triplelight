//! Carry a sorted stream through overlapping child projections. Reserve
//! one position per pending right row, not its final edge mass. After
//! the left subtree completes, its entire region is reusable.
use super::{Bands, Bits, Level, Projection, Span, Work};
type Leaf<'a> = dyn FnMut(u32, &mut [u32], &mut Work) -> bool + 'a;

impl Level {
    pub(super) fn digits<const BACKWARD: bool>(
        &self,
        rows: Span,
        w: &mut Work,
        mut visit: impl FnMut(usize, bool, bool),
    ) {
        for offset in (0..rows.len()).step_by(64) {
            let n = (rows.len() - offset).min(64);
            let first = if BACKWARD {
                rows.len() - offset - n
            } else {
                offset
            };
            let base = rows.start + first;
            let (l, r) = match self {
                Self::Ternary(t) => t.words(base, n, w).into(),
                Self::Both(_) => (u64::MAX, u64::MAX),
                Self::Choice(bits) => {
                    let r = bits.slice(base, n, w);
                    (!r, r)
                }
                Self::Branch(a, b) => (a.slice(base, n, w), b.slice(base, n, w)),
            };
            for i in 0..n {
                let j = if BACKWARD { n - 1 - i } else { i };
                let bit = 1 << j;
                visit(first + j, l & bit != 0, r & bit != 0);
            }
        }
    }

    fn separate(
        &self,
        rows: Span,
        [l, r]: [usize; 2],
        tags: &mut [u32],
        tmp: &mut [u32],
        w: &mut Work,
    ) {
        let tail = tags.len() - r;
        debug_assert!(l <= tail && tmp.len() >= l.min(r));
        w.sorted += (l + r - rows.len()) as u64;
        if l == rows.len() && r == rows.len() {
            tags.copy_within(..l, tail);
            w.buffered += l as u64;
            return;
        }
        w.buffered += (l + r + l.min(r)) as u64;
        if r <= l {
            let mut a = 0;
            let mut b = 0;
            self.digits::<false>(rows, w, |i, left, right| {
                let tag = tags[i];
                if left {
                    tags[a] = tag;
                    a += 1;
                }
                if right {
                    tmp[b] = tag;
                    b += 1;
                }
            });
            debug_assert_eq!([a, b], [l, r]);
            tags[tail..].copy_from_slice(&tmp[..r]);
        } else {
            let mut a = l;
            let mut b = tags.len();
            self.digits::<true>(rows, w, |i, left, right| {
                let tag = tags[i];
                if right {
                    b -= 1;
                    tags[b] = tag;
                }
                if left {
                    a -= 1;
                    tmp[a] = tag;
                }
            });
            debug_assert_eq!([a, b], [0, tail]);
            tags[..l].copy_from_slice(&tmp[..l]);
        }
    }
}

fn expand_tags(cuts: &Bits, rows: Span, tags: &mut [u32], w: &mut Work) -> Span {
    let edges = cuts.expand(rows.clone(), w);
    let tags = &mut tags[..edges.len()];
    let extra = tags.len() - rows.len();
    if extra != 0 {
        tags.copy_within(..rows.len(), extra);
        let mut next = extra;
        cuts.runs(edges.clone(), w, |run, _| {
            let tag = tags[next];
            next += 1;
            tags[run].fill(tag);
            true
        });
        w.buffered += (tags.len() + rows.len()) as u64;
        w.sorted += extra as u64;
    }

    edges
}

impl Bands {
    pub(in super::super::super) fn carry_forks(
        &self,
        rows: Span,
        tags: &mut [u32],
        tmp: &mut [u32],
        w: &mut Work,
        emit: &mut Leaf,
    ) -> bool {
        if let Some(split) = self.detached() {
            return split.carry(rows, tags, tmp, w, emit);
        }
        w.sorted += rows.len() as u64;
        if let Some(flat) = self.flat() {
            let edges = expand_tags(self.starts(), rows, tags, w);
            return flat.carry_tail(edges.clone(), &mut tags[..edges.len()], tmp, w, emit);
        }
        self.branch()
            .unwrap()
            .route((0, 0), rows, tags, tmp, w, emit)
    }
}

impl Projection<'_> {
    pub(super) fn route(
        &self,
        (depth, base): (usize, u32),
        rows: Span,
        tags: &mut [u32],
        tmp: &mut [u32],
        w: &mut Work,
        emit: &mut Leaf,
    ) -> bool {
        if rows.is_empty() {
            return true;
        }
        let Some(level) = self.tree.levels.get(depth) else {
            if self.tree.suffix == 0 {
                return emit(base, &mut tags[..rows.len()], w);
            }
            let edges = expand_tags(self.packets, rows, tags, w);
            let tags = &mut tags[..edges.len()];
            return self
                .suffix
                .carry_tail(edges, tags, tmp, w, &mut |o, g, w| emit(base + o, g, w));
        };
        let l = level.child(&rows, false, w);
        let r = level.child(&rows, true, w);
        let high = 1 << (self.tree.levels.len() + self.tree.suffix - depth - 1);
        if l.is_empty() {
            return self.route((depth + 1, base + high), r, tags, tmp, w, emit);
        }
        if r.is_empty() {
            return self.route((depth + 1, base), l, tags, tmp, w, emit);
        }
        level.separate(rows, [l.len(), r.len()], tags, tmp, w);
        let tail = tags.len() - r.len();
        if !self.route((depth + 1, base), l, &mut tags[..tail], tmp, w, emit) {
            return false;
        }
        tags.copy_within(tail.., 0);
        w.buffered += r.len() as u64;
        self.route((depth + 1, base + high), r, tags, tmp, w, emit)
    }
}
