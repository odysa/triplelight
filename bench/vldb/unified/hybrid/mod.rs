//! Lossless role or vertex classes over one succinct relation. Every class
//! owns its least original ID. Only nonidentity mappings occupy alias slots.
mod directory;
mod expand;
mod gap;
mod grouping;
use gap::Gap;
mod leaders;
pub mod reach;
use leaders::Walk;
#[cfg(test)]
mod tests;
use super::{
    image::{malformed, Decoder, Encoder},
    Relation,
};
use crate::contract::{Index, Order, Size, Triple, Work};
use directory::{classes, Directory};
use std::io;

type Posting = (Order, [u64; 2]);
const MAGIC: u64 = u64::from_le_bytes(*b"TLFIBR01");

/// JOINT shares class membership across S and O. Predicates always keep
/// their original IDs, even if an IRI also appears as an endpoint.
pub struct Fibers<const JOINT: bool> {
    gap: Gap,
    walk: Walk,
    core: Relation,
    subjects: Directory,
    objects: Option<Directory>,
    rows: u64,
}

impl<const JOINT: bool> Fibers<JOINT> {
    fn directory(&self, axis: usize) -> Option<&Directory> {
        match axis {
            0 => Some(&self.subjects),
            1 => None,
            2 => Some(self.objects.as_ref().unwrap_or(&self.subjects)),
            _ => unreachable!(),
        }
    }

    fn prefix(&self, order: Order, values: &[u64], w: &mut Work) -> Triple {
        let mut result = [0; 3];
        for (slot, &v) in values.iter().enumerate() {
            result[slot] = self
                .directory(order[slot])
                .map_or(v, |d| d.representative(v, w));
        }
        result
    }

    fn head(&self, p: Posting, w: &mut Work) -> Posting {
        let [a, b, _] = self.prefix(p.0, &p.1, w);
        (p.0, [a, b])
    }

    fn weight(&self, axis: usize, value: u64, w: &mut Work) -> u64 {
        self.directory(axis)
            .map_or(1, |d| 1 + d.span(value, 0, None, w).len() as u64)
    }

    fn write_maps(&self, out: Option<&mut dyn io::Write>) -> io::Result<Size> {
        let mut writer = Encoder::begin(out);
        writer.header(&[MAGIC, JOINT as u64, self.rows])?;
        self.subjects.encode(&mut writer)?;
        if let Some(objects) = &self.objects {
            objects.encode(&mut writer)?;
        }
        writer.finish()
    }

    /// This dispatch is valid because the intermediate endpoint x uses the
    /// same class on both sides. The independent-role variant must transfer
    /// every x to its subject class before using that row.
    pub fn aggregate(&self, s: u64, [p, q, r]: Triple, w: &mut Work) -> u128 {
        let root = self.subjects.representative(s, w);
        let mut follow = Work::default();
        let mut sum = 0;
        self.core
            .visit([0, 1, 2], &[root, p], 0, None, w, &mut |[_, _, x]| {
                let mut local = Work::default();
                let mut add = |head, weight| {
                    let n = self.weighted_overlap(
                        ([0, 1, 2], [head, q]),
                        ([0, 1, 2], [root, r]),
                        &mut follow,
                    );
                    sum += u128::from(weight) * u128::from(n);
                };
                if JOINT {
                    let count = self.weight(2, x, &mut local);
                    add(x, count);
                } else {
                    let d = self.objects.as_ref().unwrap();
                    add(self.subjects.representative(x, &mut local), 1);
                    for i in d.span(x, 0, None, &mut local) {
                        let id = d.member(i, &mut local);
                        add(self.subjects.representative(id, &mut local), 1);
                    }
                }
                merge(&mut follow, local);
                true
            });
        merge(w, follow);
        sum
    }

    fn weighted_overlap(&self, a: Posting, b: Posting, w: &mut Work) -> u64 {
        let mut total = 0;
        let mut extra = Work::default();
        self.core.intersect(a, b, w, &mut |v| {
            total += self.weight(a.0[2], v, &mut extra);
            true
        });
        merge(w, extra);
        total
    }
}

fn merge(w: &mut Work, added: Work) {
    w.read_bytes += added.read_bytes;
    w.decoded += added.decoded;
    w.buffered += added.buffered;
    w.sorted += added.sorted;
}

impl<const JOINT: bool> Index for Fibers<JOINT> {
    const NAME: &'static str = if JOINT { "joint-fibers" } else { "role-fibers" };
    const METERED: bool = true;
    fn build(sorted: &[Triple]) -> Self {
        if let Some(grouped) = grouping::build(sorted) {
            return grouped;
        }
        let s = classes(sorted, JOINT, true);
        let o = (!JOINT).then(|| classes(sorted, true, false));
        let mut rows = 0;
        let mut reduced = Vec::new();
        let objects = o.as_ref().unwrap_or(&s);
        let mut next = 0;
        for same in sorted.chunk_by(|a, b| a == b) {
            rows += 1;
            let [subject, _, object] = same[0];
            while next < s.len() && s[next].0 < subject {
                next += 1;
            }
            if s.get(next).is_some_and(|p| p.0 == subject) {
                continue;
            }
            if objects.binary_search_by_key(&object, |p| p.0).is_err() {
                reduced.push(same[0]);
            }
        }
        Self {
            gap: Gap::current(),
            walk: Walk::current(),
            core: Relation::build(&reduced),
            subjects: Directory::build(&s),
            objects: o.map(|v| Directory::build(&v)),
            rows,
        }
    }

    fn size(&self) -> Size {
        let mut n = self.core.size();
        let d = self.write_maps(None).unwrap();
        n.framing += d.framing + 8;
        n.navigation += d.navigation;
        n.payload += d.payload;
        n
    }

    fn write(&self, out: &mut dyn io::Write) -> io::Result<()> {
        let m = self.write_maps(None)?;
        let len = m.framing + m.navigation + m.payload;
        out.write_all(&len.to_le_bytes())?;
        self.write_maps(Some(out))?;
        self.core.write(out)
    }

    fn open(bytes: &[u8]) -> io::Result<Self> {
        let (len, body) = bytes.split_first_chunk::<8>().ok_or_else(malformed)?;
        let n = usize::try_from(u64::from_le_bytes(*len)).map_err(|_| malformed())?;
        let (map, core) = body.split_at_checked(n).ok_or_else(malformed)?;
        let mut r = Decoder::checked(map)?;
        if r.word()? != MAGIC || r.word()? != JOINT as u64 {
            return Err(malformed());
        }
        let rows = r.word()?;
        let subjects = Directory::decode(&mut r)?;
        let objects = if JOINT {
            None
        } else {
            Some(Directory::decode(&mut r)?)
        };
        if !r.exhausted() {
            return Err(malformed());
        }
        let core = Relation::open(core)?;
        Ok(Self {
            gap: Gap::current(),
            walk: Walk::current(),
            core,
            subjects,
            objects,
            rows,
        })
    }

    fn visit(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        hi: Option<u64>,
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        if hi.is_some_and(|h| lo >= h) {
            return;
        }
        if prefix.is_empty()
            && self.core.terminals.is_none()
            && matches!(self.walk, Walk::Page | Walk::Both)
        {
            return self.groups(order, lo, hi, w, emit);
        }
        let key = self.prefix(order, prefix, w);
        if prefix.len() == 3 || (prefix.len() == 2 && order[2] == 1) {
            self.core
                .visit(order, &key[..prefix.len()], lo, hi, w, &mut |mut row| {
                    for (&axis, &value) in order.iter().zip(prefix) {
                        row[axis] = value;
                    }
                    emit(row)
                });
        } else if prefix.len() == 2 {
            self.tail(
                order,
                [key[0], key[1]],
                [prefix[0], prefix[1]],
                (lo, hi),
                w,
                emit,
            );
        } else {
            self.expanded(order, prefix, &key[..prefix.len()], (lo, hi), w, emit);
        }
    }

    fn seek(&self, order: Order, prefix: &[u64], lo: u64, w: &mut Work) -> Option<Triple> {
        if matches!(self.walk, Walk::Step | Walk::Both) && prefix.len() < 3 {
            if lo == 0 || order[prefix.len()] == 1 {
                return self.minimum(order, prefix, lo, w);
            }
            if prefix.is_empty() && self.core.terminals.is_none() {
                return self.first_group(order, lo, w);
            }
            if self.gap != Gap::Expand && !prefix.is_empty() {
                return self.repair(order, prefix, lo, w);
            }
        }
        let mut first = None;
        self.visit(order, prefix, lo, None, w, &mut |row| {
            first = Some(row);
            false
        });
        first
    }

    fn count(&self, order: Order, prefix: &[u64], w: &mut Work) -> u64 {
        if prefix.is_empty() {
            w.read_bytes += 8;
            return self.rows;
        }
        let key = self.prefix(order, prefix, w);
        if prefix.len() == 3 || (prefix.len() == 2 && order[2] == 1) {
            return self.core.count(order, &key[..prefix.len()], w);
        }
        let mut extra = Work::default();
        let mut sum = 0;
        self.core
            .visit(order, &key[..prefix.len()], 0, None, w, &mut |row| {
                sum += order[prefix.len()..]
                    .iter()
                    .map(|&i| self.weight(i, row[i], &mut extra))
                    .product::<u64>();
                true
            });
        merge(w, extra);
        sum
    }

    fn intersect_count(&self, a: Posting, b: Posting, w: &mut Work) -> u64 {
        if a.0[2] == b.0[2] || (JOINT && a.0[2] != 1 && b.0[2] != 1) {
            let ah = self.head(a, w);
            let bh = self.head(b, w);
            self.weighted_overlap(ah, bh, w)
        } else {
            let mut n = 0;
            self.intersect(a, b, w, &mut |_| {
                n += 1;
                true
            });
            n
        }
    }
}
