use super::super::Relation;
use super::{certificates, directory::candidates, probe::charge, Members, Terminals};
use crate::contract::{Index, Order, Work};

type Binding = (Order, [u64; 2]);

fn pair((order, key): Binding) -> [u64; 2] {
    if order[0] == 2 {
        key
    } else {
        [key[1], key[0]]
    }
}

fn sp((order, key): Binding) -> [u64; 2] {
    if order[0] == 0 {
        key
    } else {
        [key[1], key[0]]
    }
}

impl Terminals {
    fn common_subjects(
        &self,
        a: &Members,
        b: &Members,
        w: &mut Work,
        out: Option<&mut dyn FnMut(u64) -> bool>,
    ) -> u64 {
        let Some(emit) = out else {
            return a.common(b, w);
        };
        let (l, r) = if a.ones() < b.ones() { (a, b) } else { (b, a) };
        let mut hits = 0;
        let mut at = 0;
        while let Some(s) = l.next_one(at, w) {
            if r.test(s, w) {
                hits += 1;
                if !emit(self.subjects.get(s, w)) {
                    break;
                }
            }
            at = s + 1;
        }
        hits
    }

    fn mixed_subjects(
        &self,
        base: &Relation,
        row: &Members,
        cold: Binding,
        w: &mut Work,
        mut out: Option<&mut dyn FnMut(u64) -> bool>,
    ) -> u64 {
        let Some(ids) = base.fixed(cold.0, &cold.1, w) else {
            return 0;
        };
        let Some(query) = base.tail(0, ids, w) else {
            return 0;
        };
        if certificates()
            && out.is_none()
            && row.ones() == self.subjects.len()
            && self.subjects.covers(&base.domain[0])
        {
            return base.cardinality(query, w) as u64;
        }
        let mut hits = 0;
        base.enumerate(query, 0..base.domain[0].len(), w, &mut |ordinal, w| {
            let id = base.domain[0].get(ordinal, w);
            if self.subjects.lookup(id, w).is_some_and(|s| row.test(s, w)) {
                hits += 1;
                return out.as_mut().is_none_or(|emit| emit(id));
            }
            true
        });
        hits
    }

    /// All predicates of an object leave the matrix together. The two O
    /// intersections are disjoint, so their cardinalities are additive.
    fn common_objects(
        &self,
        base: &Relation,
        a: Binding,
        b: Binding,
        w: &mut Work,
        out: Option<&mut dyn FnMut(u64) -> bool>,
    ) -> u64 {
        let [s, p] = sp(a);
        let [t, q] = sp(b);
        let (Some(s), Some(t)) = (self.subjects.lookup(s, w), self.subjects.lookup(t, w)) else {
            return base.meet(a, b, w, out);
        };
        if out.is_none() && s.max(t) < self.complete_until {
            w.read_bytes += 16;
            let n = if p == q && self.rows[0].key[1] == p {
                self.rows.len()
            } else {
                0
            };
            return n as u64 + base.meet(a, b, w, None);
        }
        let mut cover = u16::MAX;
        if let Some(directory) = &self.directory {
            w.read_bytes += 16;
            if p != q || p != self.rows[0].key[1] {
                return base.meet(a, b, w, out);
            }
            let (degree, left) = directory.get(s, w);
            if s == t && out.is_none() {
                return degree as u64 + base.meet(a, b, w, None);
            }
            if out.is_none() {
                if let Some(count) = directory.common(s, t, &self.rows, w) {
                    return count + base.meet(a, b, w, None);
                }
            }
            cover = left & directory.get(t, w).1;
            if cover == 0 {
                return base.meet(a, b, w, out);
            }
        }
        let reuse = (certificates() || self.directory.is_some()) && p == q;
        let mut hot = Vec::new();
        let mut matches = 0;
        for row in candidates(cover, self.rows.len()).flat_map(|r| &self.rows[r]) {
            w.read_bytes += self.row_bytes();
            let [o, prop] = row.key;
            if prop == p
                && row.bits.test(s, w)
                && if reuse {
                    row.bits.test(t, w)
                } else {
                    self.lookup([o, q], w).is_some_and(|bits| bits.test(t, w))
                }
            {
                matches += 1;
                if out.is_some() {
                    hot.push(o);
                    w.buffered += 1;
                }
            }
        }
        let Some(emit) = out else {
            return matches + base.meet(a, b, w, None);
        };
        let (mut next, mut hits, mut more) = (0, 0, true);
        base.meet(
            a,
            b,
            w,
            Some(&mut |id| {
                while next < hot.len() && hot[next] < id {
                    hits += 1;
                    more = emit(hot[next]);
                    next += 1;
                    if !more {
                        return false;
                    }
                }
                hits += 1;
                more = emit(id);
                more
            }),
        );
        if more {
            for &id in &hot[next..] {
                hits += 1;
                if !emit(id) {
                    break;
                }
            }
        }
        hits
    }

    pub(in super::super) fn meet(
        &self,
        base: &Relation,
        a: Binding,
        b: Binding,
        w: &mut Work,
        mut out: Option<&mut dyn FnMut(u64) -> bool>,
    ) -> u64 {
        if a.0[2] == 0 && b.0[2] == 0 {
            return match (self.lookup(pair(a), w), self.lookup(pair(b), w)) {
                (Some(x), Some(y)) => self.common_subjects(x, y, w, out),
                (Some(x), None) => self.mixed_subjects(base, x, b, w, out),
                (None, Some(y)) => self.mixed_subjects(base, y, a, w, out),
                (None, None) => base.meet(a, b, w, out),
            };
        }
        if a.0[2] == 2 && b.0[2] == 2 {
            return self.common_objects(base, a, b, w, out);
        }
        // Mixed roles have no common ordinal alphabet. Merge the external
        // IDs from the two ordered streams and charge all partial work.
        let mut left = Vec::new();
        base.visit(a.0, &a.1, 0, None, w, &mut |t| {
            left.push(t[a.0[2]]);
            true
        });
        w.buffered += left.len() as u64;
        if left.is_empty() {
            return 0;
        }
        let (mut i, mut n) = (0, 0);
        let mut extra = Work::default();
        base.visit(b.0, &b.1, 0, None, &mut extra, &mut |t| {
            let id = t[b.0[2]];
            while i < left.len() && left[i] < id {
                i += 1;
            }
            if i == left.len() {
                return false;
            }
            if left[i] == id {
                n += 1;
                i += 1;
                if out.as_mut().is_some_and(|emit| !emit(id)) {
                    return false;
                }
            }
            i < left.len()
        });
        charge(w, extra);
        n
    }
}
