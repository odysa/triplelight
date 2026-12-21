//! Class representatives are coordinate minima. A full logical domain is
//! therefore a disjoint merge of the core alphabet and the alias keys.
//! A shared directory may contain a class inactive in this role. Probing
//! its representative filters these keys without another membership index.
use super::{Fibers, Index, Order, Triple, Work};
use crate::succinct::alphabet::Alphabet;

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Walk {
    Expand,
    Step,
    Page,
    Both,
}

impl Walk {
    pub(super) fn current() -> Self {
        match std::env::var("TL_FIBER_WALK").as_deref() {
            Ok("step") => Self::Step,
            Ok("page") => Self::Page,
            Ok("both") => Self::Both,
            _ => Self::Expand,
        }
    }
}

struct Stream<'a> {
    ids: &'a Alphabet,
    cursor: usize,
    peek: Option<u64>,
}

impl<'a> Stream<'a> {
    fn new(ids: &'a Alphabet, lo: u64, w: &mut Work) -> Self {
        let cursor = ids.lower(lo, w);
        Self {
            ids,
            cursor,
            peek: (cursor < ids.len()).then(|| ids.get(cursor, w)),
        }
    }

    fn advance(&mut self, w: &mut Work) {
        self.cursor += 1;
        self.peek = (self.cursor < self.ids.len()).then(|| self.ids.get(self.cursor, w));
    }
}

impl<const JOINT: bool> Fibers<JOINT> {
    /// Visit each in-range ID once. A joint alias with no incidence in
    /// this role simply produces an empty prefix. Terminal-only IDs can
    /// be absent from the core alphabet, so the caller excludes that case.
    fn leaders(
        &self,
        axis: usize,
        lo: u64,
        hi: Option<u64>,
        w: &mut Work,
        mut group: impl FnMut(u64, &mut Work) -> bool,
    ) {
        let mut base = Stream::new(&self.core.domain[axis], lo, w);
        let mut extra = self
            .directory(axis)
            .map(|d| Stream::new(d.aliases(), lo, w));
        loop {
            let (id, source) = match (base.peek, extra.as_mut()) {
                (Some(x), Some(other)) if other.peek.is_some_and(|y| y < x) => {
                    (other.peek.unwrap(), other)
                }
                (Some(x), _) => (x, &mut base),
                (None, Some(other)) if other.peek.is_some() => (other.peek.unwrap(), other),
                _ => return,
            };
            if hi.is_some_and(|end| id >= end) || !group(id, w) {
                return;
            }
            source.advance(w);
        }
    }

    pub(super) fn groups(
        &self,
        order: Order,
        lo: u64,
        hi: Option<u64>,
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        self.leaders(order[0], lo, hi, w, |id, w| {
            let mut live = true;
            self.visit(order, &[id], 0, None, w, &mut |row| {
                live = emit(row);
                live
            });
            live
        });
    }

    /// A minimum unconstrained suffix is a quotient suffix. All aliases
    /// are strictly larger than their representative in the same role.
    pub(super) fn minimum(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        w: &mut Work,
    ) -> Option<Triple> {
        let key = self.prefix(order, prefix, w);
        let mut row = self.core.seek(order, &key[..prefix.len()], lo, w)?;
        for (&axis, &id) in order.iter().zip(prefix) {
            row[axis] = id;
        }
        Some(row)
    }

    pub(super) fn first_group(&self, order: Order, lo: u64, w: &mut Work) -> Option<Triple> {
        let mut result = None;
        self.leaders(order[0], lo, None, w, |id, w| {
            result = self.minimum(order, &[id], 0, w);
            result.is_none()
        });
        result
    }
}
