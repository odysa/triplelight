//! Terminal order and projection over a bag of bindings. Codes preserve
//! physical IDs, ranks supply comparisons, and stable passes preserve ties.
use super::{MAX_ROWS, lexical_ranks};
use crate::id_hash::IdMap;
use crate::model::{TermId, id_tag};
use crate::storage::Dictionary;
use crate::{Ctx, Row, Snapshot, UNBOUND};

const WIDTH: usize = 4;

#[derive(Clone, Copy)]
struct Run {
    codes: [u16; WIDTH],
    copies: u32,
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(crate) fn project_reordered(
        &self,
        rows: &[Row],
        keys: &[(usize, bool)],
        projection: &[usize],
    ) -> Option<Vec<TermId>> {
        project_rows(self.snap, rows, keys, projection, true, || self.check())
    }

    // Materialized control. It deliberately retains the standard sort and
    // projection costs while requiring the same tie safety as grouping.
    pub(crate) fn validate_reordered(&self, rows: &[Row], keys: &[(usize, bool)]) -> Option<()> {
        let mut columns = Columns::default();
        for (i, row) in rows.iter().enumerate() {
            if i.is_multiple_of(1024) {
                self.check();
            }
            for &(col, _) in keys {
                let id = *row.get(col)?;
                if id_tag::of(id) != id_tag::IRI {
                    return None;
                }
                columns.code(id)?;
            }
        }
        lexical_ranks(self.snap, columns.codes, true, &|| self.check())?;
        Some(())
    }

    pub(crate) fn project_ranked(
        &self,
        rows: &[Row],
        keys: &[(usize, bool)],
        projection: &[usize],
    ) -> Option<Vec<TermId>> {
        compact(self.snap, rows, keys, projection, || self.check())
    }
}

/// The input stays intact until there is a complete answer. Only adjacent
/// equal code tuples can be folded before sorting. Distinct stored IDs can
/// decode to the same lexical key and must not be reordered within that tie.
pub(super) fn compact(
    dict: &(impl Dictionary + ?Sized),
    rows: &[Row],
    keys: &[(usize, bool)],
    projection: &[usize],
    check: impl Fn(),
) -> Option<Vec<TermId>> {
    project_rows(dict, rows, keys, projection, false, check)
}

fn project_rows(
    dict: &(impl Dictionary + ?Sized),
    rows: &[Row],
    keys: &[(usize, bool)],
    projection: &[usize],
    reordered: bool,
    check: impl Fn(),
) -> Option<Vec<TermId>> {
    if !(2..=MAX_ROWS).contains(&rows.len())
        || !(1..=WIDTH).contains(&keys.len())
        || !(1..=WIDTH).contains(&projection.len())
        || projection.iter().any(|&k| k >= keys.len())
    {
        return None;
    }
    check();
    let mut columns = Columns::default();
    let mut runs: Vec<Run> = Vec::new();
    runs.try_reserve_exact(rows.len()).ok()?;
    // Consecutive rows often share an anchor or an endpoint. Carry its
    // interned code forward, and flag only columns that ever change.
    let mut previous = [UNBOUND; WIDTH];
    let mut tuple = [0; WIDTH];
    let mut varying = 0u8;
    for (i, row) in rows.iter().enumerate() {
        if i.is_multiple_of(1024) {
            check();
        }
        let mut changed = 0u8;
        for (k, &(col, _)) in keys.iter().enumerate() {
            let id = *row.get(col)?;
            if id_tag::of(id) != id_tag::IRI {
                return None;
            }
            if id == previous[k] {
                continue;
            }
            previous[k] = id;
            changed |= 1 << k;
            tuple[k] = columns.code(id)?;
        }
        if i != 0 {
            varying |= changed;
        }
        if changed == 0 {
            runs.last_mut()?.copies += 1;
        } else {
            runs.push(Run {
                codes: tuple,
                copies: 1,
            });
        }
    }

    Records {
        columns,
        runs,
        rows: rows.len(),
        varying,
    }
    .finish(dict, keys, projection, reordered, check)
}

mod lanes;

#[derive(Default)]
struct Columns {
    codes: IdMap<u16>,
    originals: Vec<TermId>,
}

impl Columns {
    fn code(&mut self, id: TermId) -> Option<u16> {
        if let Some(&code) = self.codes.get(&id) {
            return Some(code);
        }
        let code = u16::try_from(self.originals.len()).ok()?;
        self.codes.try_reserve(1).ok()?;
        self.originals.try_reserve(1).ok()?;
        self.codes.insert(id, code);
        self.originals.push(id);
        Some(code)
    }
}

#[derive(Default)]
struct Records {
    columns: Columns,
    runs: Vec<Run>,
    rows: usize,
    varying: u8,
}
impl Records {
    fn push(&mut self, codes: [u16; WIDTH], copies: u32) {
        self.rows += copies as usize;
        if let Some(prev) = self.runs.last_mut() {
            if codes == prev.codes {
                prev.copies += copies;
                return;
            }
            for (i, &code) in codes.iter().enumerate() {
                self.varying |= u8::from(code != prev.codes[i]) << i;
            }
        }
        self.runs.push(Run { codes, copies });
    }
    fn finish(
        self,
        dict: &(impl Dictionary + ?Sized),
        keys: &[(usize, bool)],
        projection: &[usize],
        reordered: bool,
        check: impl Fn(),
    ) -> Option<Vec<TermId>> {
        let Self {
            columns: Columns { codes, originals },
            mut runs,
            rows,
            varying,
        } = self;
        let ranks = lexical_ranks(dict, codes, reordered, &check)?;
        let passes = distribute(&mut runs, keys, varying, &ranks, &check)?;
        // Expand only final columns. No full-row permutation or hidden-slot clearing.
        let mut ids = Vec::new();
        ids.try_reserve_exact(rows.checked_mul(projection.len())?)
            .ok()?;
        let mut emitted = 0usize;
        for run in &runs {
            let mut values = [TermId(0); WIDTH];
            for (value, &key) in values.iter_mut().zip(projection) {
                *value = originals[run.codes[key] as usize];
            }
            for _ in 0..run.copies {
                if emitted.is_multiple_of(1024) {
                    check();
                }
                ids.extend_from_slice(&values[..projection.len()]);
                emitted += 1;
            }
        }
        debug_assert_eq!(emitted, rows);
        if std::env::var("TL_ORDERED_PROJECT_TRACE").as_deref() == Ok("1") {
            eprintln!(
                "ORDERED223 packed rows={emitted} runs={} keys={} distinct={} varying={} passes={passes}",
                runs.len(),
                keys.len(),
                ranks.len(),
                varying.count_ones()
            );
        }
        Some(ids)
    }
}

/// Stable least-significant-key first distribution. Offsets and copy counts
/// fit u32 because the source row cap is 2^20. A monotone key requires no
/// scatter. Its existing order already respects every less significant key.
fn distribute(
    runs: &mut Vec<Run>,
    keys: &[(usize, bool)],
    varying: u8,
    ranks: &[u16],
    check: &impl Fn(),
) -> Option<usize> {
    if varying == 0 {
        return Some(0);
    }
    let mut scratch = Vec::new();
    let mut bins = Vec::new();
    bins.try_reserve_exact(ranks.len()).ok()?;
    bins.resize(ranks.len(), 0u32);
    let mut passes = 0;
    for (k, &(_, desc)) in keys.iter().enumerate().rev() {
        if varying & (1 << k) == 0 {
            continue;
        }
        let bucket = |run: &Run| {
            let rank = ranks[run.codes[k] as usize] as usize;
            if desc { ranks.len() - 1 - rank } else { rank }
        };
        bins.fill(0);
        let mut previous = 0;
        let mut monotone = true;
        for (i, run) in runs.iter().enumerate() {
            if i.is_multiple_of(1024) {
                check();
            }
            let slot = bucket(run);
            monotone &= previous <= slot;
            previous = slot;
            bins[slot] += 1;
        }
        if monotone {
            continue;
        }
        if scratch.is_empty() {
            scratch.try_reserve_exact(runs.len()).ok()?;
            scratch.resize(runs.len(), runs[0]);
        }
        let mut start = 0;
        for (i, offset) in bins.iter_mut().enumerate() {
            if i.is_multiple_of(4096) {
                check();
            }
            let count = *offset;
            *offset = start;
            start += count;
        }
        for (i, run) in runs.iter().enumerate() {
            if i.is_multiple_of(1024) {
                check();
            }
            let offset = &mut bins[bucket(run)];
            scratch[*offset as usize] = *run;
            *offset += 1;
        }
        std::mem::swap(runs, &mut scratch);
        passes += 1;
    }
    Some(passes)
}
