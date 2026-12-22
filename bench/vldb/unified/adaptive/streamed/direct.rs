//! Two passes over borrowed SPO. The first sizes one local integer per
//! edge. The second writes each subject gap exactly once and assigns
//! subject ranks to those integers. Object names stay in the sort key
//! until the band builder can emit the final gaps and both directions.
mod slots;
#[cfg(test)]
mod tests;
use crate::{
    adaptive::{
        packed::{Draft, Endpoints},
        Matrix, Part, Policy, Relation, Strategy,
    },
    contract::Triple,
};
use slots::Slots;
use std::{collections::BTreeMap, io};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum SortPlan {
    Ordinal,
    Wide,
    Fit,
}

impl SortPlan {
    pub(crate) const ALL: [Self; 3] = [Self::Ordinal, Self::Wide, Self::Fit];
}

#[derive(Default)]
pub(crate) struct BuildBill {
    pub(crate) slot_rows: [usize; 4],
    pub(crate) slot_bytes: usize,
    pub(crate) scratch_peak: usize,
    pub(crate) seen_bytes: usize,
    pub(crate) groups: usize,
    pub(crate) segments: usize,
    pub(crate) subjects: usize,
    pub(crate) objects: usize,
    pub(crate) predicates: usize,
}

struct Domain {
    first: u64,
    last: u64,
    low: u64,
    high: u64,
    count: usize,
    rows: usize,
}

impl Domain {
    fn census(source: &[Triple]) -> io::Result<BTreeMap<u64, Self>> {
        let mut result = BTreeMap::new();
        let mut prior = None;
        for &triple @ [s, p, o] in source {
            if prior == Some(triple) {
                continue;
            }
            if prior.is_some_and(|r| r > triple) {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidData,
                    "expected ascending SPO",
                ));
            }
            prior = Some(triple);
            let d = result.entry(p).or_insert(Self {
                first: s,
                last: s,
                low: o,
                high: o,
                count: 0,
                rows: 1,
            });
            d.count += 1;
            d.rows += usize::from(s != d.last);
            d.last = s;
            d.low = d.low.min(o);
            d.high = d.high.max(o);
        }
        Ok(result)
    }
}

struct Pending {
    first: u64,
    last: u64,
    row: usize,
    offsets: Draft,
    slots: Slots,
    count: usize,
}

impl Pending {
    fn new(d: Domain, plan: SortPlan, bill: &mut BuildBill) -> Self {
        bill.subjects += d.rows;
        let excess = d.last - d.first - (d.rows - 1) as u64;
        // The first gap is always zero, already present in the array.
        Self {
            first: d.first,
            last: d.first,
            row: 0,
            offsets: Draft::blank(d.rows, excess),
            slots: Slots::new(&d, plan, bill),
            count: d.count,
        }
    }

    fn push(&mut self, at: usize, subject: u64, object: u64) {
        if subject != self.last {
            self.row += 1;
            self.offsets
                .put(self.row, subject - self.first - self.row as u64);
            self.last = subject;
        }
        self.slots.push(at, self.row, object);
    }

    fn finish(
        self,
        predicate: u64,
        source: &[Triple],
        policy: Policy,
        live: &mut usize,
        bill: &mut BuildBill,
    ) -> Part {
        let held = self.slots.bytes();
        let (grid, columns) =
            self.slots
                .assemble(self.row + 1, source, policy, |groups, tags, objects| {
                    let bytes = groups.div_ceil(64) * 8;
                    bill.scratch_peak = bill.scratch_peak.max(*live + bytes);
                    bill.seen_bytes += bytes;
                    bill.groups += groups;
                    bill.segments += tags;
                    bill.objects += objects;
                });
        *live -= held;
        Part {
            predicate,
            count: self.count,
            axes: Endpoints::gaps([(self.first, self.offsets.finish()), columns]),
            grid: Matrix::Bands(grid),
        }
    }
}

impl Relation {
    /// An opt-in construction route for unfragmented bands over a
    /// resident, sorted source. Duplicate input rows are collapsed.
    pub(crate) fn assemble(
        source: &[Triple],
        policy: Policy,
        plan: SortPlan,
    ) -> io::Result<(Self, BuildBill)> {
        if source.len() > u32::MAX as usize
            || policy.band_bits.is_some_and(|b| b > 10)
            || !matches!(policy.strategy, Strategy::Anchors | Strategy::Bands)
        {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "requires one band window",
            ));
        }
        let domains = Domain::census(source)?;
        let mut bill = BuildBill {
            predicates: domains.len(),
            ..BuildBill::default()
        };
        let mut pending = BTreeMap::new();
        for (p, d) in domains {
            pending.insert(p, Pending::new(d, plan, &mut bill));
        }
        for (at, &[s, p, o]) in source.iter().enumerate() {
            if at == 0 || source[at - 1] != source[at] {
                pending.get_mut(&p).unwrap().push(at, s, o);
            }
        }
        let mut count = 0;
        let mut parts = Vec::with_capacity(pending.len());
        let mut live = bill.slot_bytes;
        for (p, entries) in pending {
            let part = entries.finish(p, source, policy, &mut live, &mut bill);
            count += part.count as u64;
            parts.push(part);
        }
        debug_assert_eq!(live, 0);
        Ok((
            Self {
                parts,
                count,
                fragmented: false,
                routes: None,
            },
            bill,
        ))
    }
}
