//! Build the unsigned, ternary-priced relation from two ordered streams.
//! POS fixes the scatter boundaries. SPO fills each interval in PSO order.
//! The two input readers and the two completed matrices are never co-live.
use super::{
    bands::Terminal, bits::SupportRanks, image::Encoder, Alphabet, Bands, Bits, Fold, Matrix,
    O_LIMIT, P_LIMIT,
};
use crate::contract::Size;
use std::io::{self, Read, Write};

mod catalog;
mod ranks;
mod tape;
#[cfg(test)]
mod tests;
pub use catalog::Cost as InventoryCost;
use ranks::Ranks;
pub use tape::Pos;
use tape::{drain, Audit};

fn invalid(reason: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, reason)
}

/// A priori bounds. The subject budget is an upper bound, while the
/// distinct triple count must be exact. All IDs still have 64 bits.
pub struct Builder {
    n: usize,
    s: usize,
    terminal: Option<Terminal>,
}

#[derive(Debug)]
pub struct Receipt {
    pub pos_records: u64,
    pub spo_records: u64,
    pub stamp: u64,
    pub distinct: usize,
    pub groups: usize,
    pub alphabet: [usize; 3],
    pub projected: bool,
    pub clipped: bool,
    pub singleton: bool,
    pub size: Size,
    pub inventory: Option<InventoryCost>,
}

impl Builder {
    pub fn new(distinct: usize, subject_bound: usize) -> io::Result<Self> {
        if usize::BITS != 64 || distinct > O_LIMIT || (distinct > 0 && subject_bound == 0) {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "unsupported stream dimensions",
            ));
        }
        Ok(Self {
            n: distinct,
            s: subject_bound.min(distinct),
            terminal: Terminal::requested(),
        })
    }

    /// Logical simultaneous arrays in the three phases, plus an allowance
    /// for metadata, cursors and the tape reader. Excludes caller-owned I/O,
    /// allocator fragmentation and runtime overhead. Keep OS headroom.
    pub fn array_bytes(&self) -> [u64; 3] {
        let v = Bits::stream_bytes(self.n) as u64;
        let n = self.n as u64;
        let phases = [
            14 * n + 8 * self.s as u64 + 5 * v,
            12 * n + 16 * v,
            8 * n + 38 * v,
        ];
        phases.map(|bytes| bytes + (8 << 20))
    }

    /// Check the grant before opening any input. Each reader is opened
    /// exactly once and the first is drained and dropped before the second.
    pub fn write<P: Read, S: Read>(
        &self,
        grant: u64,
        format: Pos,
        pos: impl FnOnce() -> io::Result<P>,
        spo: impl FnOnce() -> io::Result<S>,
        output: &mut dyn Write,
    ) -> io::Result<Receipt> {
        if self.array_bytes().into_iter().any(|b| b > grant) {
            return Err(io::Error::new(
                io::ErrorKind::OutOfMemory,
                "stream array grant exceeded",
            ));
        }
        let plan = Inventory::collect(self.n, format, pos()?)?;
        let rows = plan.scatter(self.n, self.s, spo()?)?;
        rows.emit(plan, output, self.terminal)
    }
}

struct Inventory {
    predicates: Vec<u64>,
    ends: Vec<usize>,
    objects: Vec<u64>,
    audit: Audit,
    cost: Option<InventoryCost>,
}

impl Inventory {
    fn collect(n: usize, format: Pos, input: impl Read) -> io::Result<Self> {
        let mut predicates = Vec::with_capacity(n.min(P_LIMIT));
        let mut ends = Vec::with_capacity(predicates.capacity());
        let mut objects: Vec<u64> = Vec::with_capacity(n);
        let mut boundary = std::cmp::Ordering::Less;
        let audit = drain(input, n, Some(format), |[p, o, _], i| {
            let new = predicates.last() != Some(&p);
            if new {
                if predicates.len() == P_LIMIT {
                    return Err(invalid("too many predicates for packed scatter"));
                }
                // POS guarantees order inside each predicate interval.
                if let Some(last) = objects.last() {
                    boundary = boundary.max(last.cmp(&o));
                }
                predicates.push(p);
                ends.push(0);
            }
            *ends.last_mut().unwrap() = i + 1;
            if new || objects.last() != Some(&o) {
                objects.push(o);
            }
            Ok(())
        })?;
        let cost = catalog::distinct(
            &mut objects,
            boundary,
            8 * (predicates.capacity() + ends.capacity()),
        );
        Ok(Self {
            predicates,
            ends,
            objects,
            audit,
            cost,
        })
    }

    fn scatter(&self, n: usize, cap: usize, input: impl Read) -> io::Result<Rows> {
        let predicates = Ranks::new(&self.predicates);
        let objects = Ranks::new(&self.objects);
        let mut subjects = Vec::with_capacity(cap);
        let mut labels = Vec::with_capacity(n);
        let mut stream = vec![0u32; n];
        let mut used = vec![0u64; self.objects.len().div_ceil(64)];
        let mut previous = None;
        let mut cursor = self.ends.clone();
        if !cursor.is_empty() {
            cursor.rotate_right(1);
            cursor[0] = 0;
        }
        let audit = drain(input, n, None, |[s, p, o], _| {
            let start = subjects.last() != Some(&s);
            if start {
                if subjects.len() == cap {
                    return Err(invalid("subject bound exceeded"));
                }
                subjects.push(s);
            }
            let first = start || previous != Some(p);
            let j = predicates.find(p)?;
            let k = objects.find(o)?;
            used[k / 64] |= 1 << (k % 64);
            if first {
                labels.push(j as u16 | (u16::from(start) << 15));
                previous = Some(p);
            }
            let next = &mut cursor[j];
            if *next >= self.ends[j] {
                return Err(invalid("predicate count mismatch"));
            }
            stream[*next] = k as u32 | (u32::from(first) << 31);
            *next += 1;
            Ok(())
        })?;
        if cursor != self.ends
            || used.iter().map(|v| v.count_ones() as usize).sum::<usize>() != self.objects.len()
        {
            return Err(invalid("term inventory mismatch"));
        }
        if self.audit.sum != audit.sum {
            return Err(invalid("ordered feeds disagree"));
        }
        Ok(Rows {
            subjects,
            labels,
            stream,
            audit,
        })
    }
}

struct Rows {
    subjects: Vec<u64>,
    labels: Vec<u16>,
    stream: Vec<u32>,
    audit: Audit,
}

impl Rows {
    fn emit(
        self,
        plan: Inventory,
        out: &mut dyn Write,
        terminal: Option<Terminal>,
    ) -> io::Result<Receipt> {
        let Self {
            subjects,
            labels,
            mut stream,
            audit,
        } = self;
        let n = stream.len();
        let m = labels.len();
        let alphabet = [subjects.len(), plan.predicates.len(), plan.objects.len()];
        let marks = Bits::starts(
            n,
            stream.iter_mut().enumerate().filter_map(|(i, v)| {
                let first = *v >> 31 != 0;
                *v &= 0x7fff_ffff;
                first.then_some(i)
            }),
        );
        debug_assert_eq!(marks.ones(), m);
        let (shape, finish) = Bands::plan_marked(stream, marks, alphabet[2], terminal);
        let fold = std::env::var("TL_SUCCINCT_PIVOT").ok().and_then(|mode| {
            Fold::requested(
                &mode,
                m,
                alphabet[1],
                labels.iter().map(|v| usize::from(v & 0x7fff)),
            )
        });
        let ranks = SupportRanks::requested(m, fold.map_or(alphabet[1], Fold::low_alphabet));
        let mut writer = Encoder::basic(out, n, m, shape, ranks, fold)?;
        for ids in [subjects, plan.predicates, plan.objects] {
            Alphabet::write_sorted(ids, &mut writer)?;
        }
        ranks.write_subjects(
            Bits::starts(
                m,
                labels
                    .iter()
                    .enumerate()
                    .filter_map(|(i, v)| (v >> 15 != 0).then_some(i)),
            ),
            &mut writer,
        )?;
        let codes = labels.into_iter().map(|x| u32::from(x & 0x7fff)).collect();
        ranks.write_predicates(Matrix::predicates(codes, alphabet[1], fold), &mut writer)?;
        finish().encode(&mut writer)?;
        Ok(Receipt {
            pos_records: plan.audit.records,
            spo_records: audit.records,
            stamp: audit.sum,
            distinct: n,
            groups: m,
            alphabet,
            singleton: shape == super::bands::StreamKind::Singleton,
            projected: matches!(
                shape,
                super::bands::StreamKind::Projected
                    | super::bands::StreamKind::Composed
                    | super::bands::StreamKind::Singleton
            ),
            clipped: matches!(
                shape,
                super::bands::StreamKind::Clipped
                    | super::bands::StreamKind::Composed
                    | super::bands::StreamKind::Singleton
            ),
            size: writer.finish()?,
            inventory: plan.cost,
        })
    }
}
