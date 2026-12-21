//! Wide object orders keep one tag per edge by carrying PS ordinals.
//! For any object run the ordinal already breaks subject ties by P and
//! predicate ties by S. A charged dictionary resolves the two codes.
use super::{Bits, Matrix, Relation, Sink, Work, SLOTS};
use std::sync::OnceLock;
mod pages;

fn slots(raw: Option<&str>) -> usize {
    let Some(text) = raw else { return SLOTS };
    text.parse::<usize>()
        .ok()
        .and_then(|mib| mib.checked_mul(1 << 20))
        .and_then(|bytes| bytes.checked_sub(64 << 10))
        .map_or(0, |bytes| bytes / 4)
}

pub(super) fn grant() -> usize {
    static QUOTA: OnceLock<usize> = OnceLock::new();
    *QUOTA.get_or_init(|| match std::env::var("TL_SUCCINCT_SWEEP_MIB") {
        Ok(v) => slots(Some(&v)),
        Err(std::env::VarError::NotPresent) => SLOTS,
        Err(_) => 0,
    })
}

pub(super) fn allow() -> bool {
    policy().is_some()
}

fn policy() -> Option<bool> {
    static WIDE: OnceLock<Option<bool>> = OnceLock::new();
    *WIDE.get_or_init(|| match std::env::var("TL_SUCCINCT_WIDE").as_deref() {
        Ok("ordinal") => Some(false),
        Ok("pages") => Some(true),
        _ => None,
    })
}

enum Owners {
    Full { values: Vec<u32>, axes: Vec<u16> },
    Pages(pages::Directory),
}

impl Owners {
    #[inline]
    fn pair(&self, i: usize) -> [u32; 2] {
        match self {
            Self::Full { values, axes } => [values[i], u32::from(axes[i])],
            Self::Pages(d) => d.get(i),
        }
    }
}

fn occupancy(n: usize, m: usize) -> usize {
    n + m + m.div_ceil(2)
}

impl Relation {
    /// The temporary plane is shared between SP support expansion and
    /// label routing. An optional compact owner directory replaces 6m bytes.
    /// Test every budget and width constraint before touching the sink.
    pub(super) fn ordinal_objects(
        &self,
        flat: Option<(&Bits, &Matrix)>,
        osp: bool,
        budget: usize,
        w: &mut Work,
        emit: &mut Sink,
    ) -> bool {
        self.wide_scan(policy().unwrap_or(false), flat, osp, budget, w, emit)
    }

    fn wide_scan(
        &self,
        compress: bool,
        flat: Option<(&Bits, &Matrix)>,
        osp: bool,
        budget: usize,
        w: &mut Work,
        emit: &mut Sink,
    ) -> bool {
        let n = self.bands.edges();
        let m = self.bands.axis().ones();
        let predicates = self.domain[1].len();
        if n == 0 || n > u32::MAX as usize || predicates > 1 << 16 {
            return false;
        }
        let plan = compress
            .then(|| pages::Plan::price(m, self.domain[0].len(), predicates))
            .flatten();
        let resident = plan
            .as_ref()
            .map_or_else(|| occupancy(n, m), |p| n + p.words(m));
        if resident + n / 2 > budget {
            return false;
        }
        let tmp = if compress && !self.bands.is_detached() {
            n / 2
        } else {
            n.min(budget - resident)
        };
        if flat.is_none() && !self.bands.carry_admitted(&(0..m), n, tmp, w) {
            return false;
        }
        let mut scratch = vec![0u32; tmp];
        let mut owners = vec![0u32; m];
        self.owner_tags(&mut owners, &mut scratch, w);
        let owners = if let Some(plan) = plan {
            Owners::Pages(plan.compile(self, owners, w))
        } else {
            let mut axes = vec![0u16; m];
            for p in 0..predicates {
                axes[self.p_rows(p, w)].fill(p as u16);
            }
            w.buffered += m as u64;
            Owners::Full {
                values: owners,
                axes,
            }
        };
        let mut flush = |o: u32, run: &mut [u32], w: &mut Work| {
            let order = |&r: &u32| (owners.pair(r as usize)[0], r);
            if osp && !run.is_sorted_by_key(order) {
                run.sort_unstable_by_key(order);
                w.sorted += run.len() as u64;
            }
            run.iter().all(|&r| {
                let [s, p] = owners.pair(r as usize);
                emit([s, p, o], w)
            })
        };
        let mut tags = vec![0u32; n];
        if let Some((cuts, objects)) = flat {
            let mut row = 0;
            cuts.runs(0..n, w, |span, _| {
                tags[span].fill(row);
                row += 1;
                true
            });
            debug_assert_eq!(row as usize, m);
            w.buffered += n as u64;
            objects.carry(0..n, &mut tags, &mut scratch, w, &mut flush);
        } else {
            for (r, dst) in tags[..m].iter_mut().enumerate() {
                *dst = r as u32;
            }
            w.buffered += m as u64;
            self.bands
                .carry_forks(0..m, &mut tags, &mut scratch, w, &mut flush);
        }
        true
    }
}

#[cfg(test)]
mod tests;
