//! Prefix cardinalities and intersections avoid reconstructing triples.
//! Aligned local coordinates admit word-wise intersection. Other pairs
//! merge actual global IDs, including when a predicate is the join field.
use super::super::{matrix::Stripe, packed::Axis, Part, Relation};
use crate::contract::{Order, Work};

type Prefix = (Order, [u64; 2]);

pub(super) enum Tail<'a> {
    Neighbors(&'a Axis, Stripe<'a>),
    Chain {
        remaining: super::super::routing::Candidates<'a>,
        side: usize,
        origin: u64,
        current: Option<(&'a Axis, Stripe<'a>)>,
    },
    Predicates(std::slice::Iter<'a, Part>, u64, u64),
    Empty,
}

impl Part {
    fn contains(&self, s: u64, o: u64, work: &mut Work) -> bool {
        let Some(row) = self.axes[0].rank(s, work) else {
            return false;
        };
        let Some(col) = self.axes[1].rank(o, work) else {
            return false;
        };
        self.grid
            .stripe(0, row, col..col + 1, work)
            .next(work)
            .is_some()
    }
}

impl<'a> Tail<'a> {
    fn adjacent(part: &'a Part, side: usize, origin: u64, work: &mut Work) -> Self {
        let Some(i) = part.axes[side].rank(origin, work) else {
            return Tail::Empty;
        };
        let out = &part.axes[1 - side];
        Tail::Neighbors(out, part.grid.stripe(side, i, 0..out.len(), work))
    }

    pub(super) fn next(&mut self, work: &mut Work) -> Option<u64> {
        match self {
            Self::Empty => None,
            Self::Neighbors(axis, stripe) => Some(axis.id(stripe.next(work)?, work)),
            Self::Chain {
                remaining,
                side,
                origin,
                current,
            } => loop {
                if let Some((axis, stripe)) = current {
                    if let Some(rank) = stripe.next(work) {
                        return Some(axis.id(rank, work));
                    }
                }
                *current = match Self::adjacent(remaining.next(work)?, *side, *origin, work) {
                    Self::Neighbors(axis, stripe) => Some((axis, stripe)),
                    _ => None,
                };
            },
            Self::Predicates(parts, s, o) => {
                for part in parts.by_ref() {
                    if part.contains(*s, *o, work) {
                        work.read_bytes += 8;
                        return Some(part.predicate);
                    }
                }
                None
            }
        }
    }

    fn count(&mut self, work: &mut Work) -> u64 {
        let mut count = 0;
        if let Self::Neighbors(_, stripe) = self {
            return stripe.count(work);
        } else {
            while self.next(work).is_some() {
                count += 1;
            }
        }
        count
    }
}

impl Relation {
    pub(super) fn tail(&self, (order, values): Prefix, work: &mut Work) -> Tail<'_> {
        if order[2] == 1 {
            let s = order[0] / 2;
            return Tail::Predicates(self.parts.iter(), values[s], values[1 - s]);
        }
        let p = usize::from(order[1] == 1);
        let side = order[1 - p] / 2;
        let origin = values[1 - p];
        match self.matching(values[p], (side == 0).then_some(origin), work) {
            [] => Tail::Empty,
            [part] => Tail::adjacent(part, side, origin, work),
            parts => Tail::Chain {
                remaining: self.candidates(parts, (side == 1).then_some(origin), work),
                side,
                origin,
                current: None,
            },
        }
    }

    pub(in super::super) fn cardinality(
        &self,
        order: Order,
        prefix: &[u64],
        work: &mut Work,
    ) -> u64 {
        match prefix {
            [] => {
                work.read_bytes += 8;
                self.count
            }
            [p] if order[0] == 1 => self
                .matching(*p, None, work)
                .iter()
                .map(|part| {
                    work.read_bytes += 4;
                    part.count as u64
                })
                .sum(),
            [id] => self
                .parts
                .iter()
                .map(|part| Tail::adjacent(part, order[0] / 2, *id, work).count(work))
                .sum(),
            [a, b] => self.tail((order, [*a, *b]), work).count(work),
            [a, b, c] => {
                let mut row = [0; 3];
                for (k, v) in order.into_iter().zip([*a, *b, *c]) {
                    row[k] = v;
                }
                u64::from(
                    self.matching(row[1], Some(row[0]), work)
                        .iter()
                        .any(|p| p.contains(row[0], row[2], work)),
                )
            }
            _ => 0,
        }
    }

    pub(in super::super) fn match_tails(
        &self,
        left: Prefix,
        right: Prefix,
        work: &mut Work,
        mut emit: Option<&mut dyn FnMut(u64) -> bool>,
    ) -> u64 {
        let mut a = self.tail(left, work);
        let mut b = self.tail(right, work);
        let mut total = 0;
        if let (Tail::Neighbors(ax, u), Tail::Neighbors(bx, v)) = (&mut a, &mut b) {
            if ax.aligned(bx, work) {
                let direct = if let Some(send) = emit.as_deref_mut() {
                    u.together(v, work, Some(&mut |rank, w| send(ax.id(rank, w))))
                } else {
                    u.together(v, work, None)
                };
                if let Some(n) = direct {
                    return n;
                }
                let mut x = u.word(work);
                let mut y = v.word(work);
                while let (Some((i, bits)), Some((j, other))) = (x, y) {
                    if i == j {
                        let common = bits & other;
                        total += u64::from(common.count_ones());
                        if let Some(send) = emit.as_deref_mut() {
                            for local in super::super::packed::ones(common) {
                                if !send(ax.id(i + local, work)) {
                                    return total;
                                }
                            }
                        }
                    }
                    if i <= j {
                        x = u.word(work);
                    }
                    if i >= j {
                        y = v.word(work);
                    }
                }
                return total;
            }
        }
        let mut x = a.next(work);
        let mut y = b.next(work);
        while let (Some(i), Some(j)) = (x, y) {
            if i == j {
                total += 1;
                if let Some(send) = emit.as_deref_mut() {
                    if !send(i) {
                        return total;
                    }
                }
            }
            if i <= j {
                x = a.next(work);
            }
            if i >= j {
                y = b.next(work);
            }
        }
        total
    }
}
