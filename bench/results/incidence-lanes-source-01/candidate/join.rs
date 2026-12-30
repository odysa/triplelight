//! Exact weighted edge sum. The histograms locate residual fields and
//! supply the degree of the current posting from its enclosing E record.
mod postings;
mod stage;

use crate::{
    Cost, Policy, Result,
    degree::{Runs, pivot},
    ensure, filled,
    histogram::Histogram,
    wire::{Frame, Reads},
};

#[derive(Clone, Copy)]
struct Lane {
    used: usize,
    address: usize,
    word: u64,
}

impl Lane {
    fn empty() -> Self {
        Self {
            used: 0,
            address: usize::MAX,
            word: 0,
        }
    }

    /// Monotone access within a fixed block. Full blocks are word-aligned.
    /// A field spanning two words leaves the latter in the cache.
    #[inline(always)]
    fn fetch<const TRACE: bool>(&mut self, data: &[u64], index: usize, cost: &mut Cost) -> u64 {
        if index != self.address {
            self.word = data[index];
            self.address = index;
            if TRACE {
                cost.inverse_words += 1;
            }
        }
        self.word
    }

    #[inline(always)]
    fn lookup<const TRACE: bool>(
        &mut self,
        f: &Frame<'_>,
        ordinal: usize,
        cost: &mut Cost,
    ) -> usize {
        let bit = ordinal * f.b;
        let i = bit / 64;
        let shift = bit % 64;
        let mut x = self.fetch::<TRACE>(f.inverse, i, cost) >> shift;
        if shift + f.b > 64 {
            x |= self.fetch::<TRACE>(f.inverse, i + 1, cost) << (64 - shift);
            if TRACE {
                cost.straddles += 1;
            }
        }
        x as usize & ((1 << f.b) - 1)
    }
}

struct Sum<'a, 'b> {
    f: &'a Frame<'b>,
    runs: &'a Runs,
    beta: u64,
    value: u128,
    lanes: Vec<Lane>,
    guarded: bool,
}

impl Sum<'_, '_> {
    #[inline]
    fn visit<const TRACE: bool>(
        &mut self,
        degree: u64,
        j: usize,
        count: usize,
        cost: &mut Cost,
    ) -> Result<()> {
        let f = self.f;
        let first = j << f.b;
        let len = (f.n - first).min(1 << f.b);
        let lane = &mut self.lanes[j];
        let a = lane.used;
        let z = a + count;
        ensure(z <= len, "block overfill")?;
        lane.used = z;
        if TRACE {
            cost.cells += 1;
        }
        if degree == self.beta {
            if TRACE {
                cost.equal += count;
            }
            return Ok(());
        }
        let known = if self.guarded {
            self.runs.block(j).known(count)?
        } else {
            None
        };
        let weight = if let Some((known, complete)) = known {
            if TRACE {
                if complete {
                    cost.complete += count;
                } else {
                    cost.uniform += count;
                }
            }
            known
        } else {
            if TRACE {
                cost.fields += count;
            }
            let mut weight = 0u64;
            for rank in a..z {
                let i = lane.lookup::<TRACE>(f, first + rank, cost);
                ensure(i < len, "bad inverse slot")?;
                // <= 2^19 * 3e8, even for repeated values in corrupt data.
                weight += self.runs.at::<TRACE>(first + i, cost);
            }
            weight
        };
        let delta = u128::from(degree.abs_diff(self.beta))
            .checked_mul(weight as u128)
            .ok_or("product overflow")?;
        self.value = if degree < self.beta {
            self.value
                .checked_sub(delta)
                .ok_or("correction underflow")?
        } else {
            self.value.checked_add(delta).ok_or("correction overflow")?
        };
        Ok(())
    }

    fn finish(self) -> Result<u128> {
        let f = self.f;
        for (j, lane) in self.lanes.iter().enumerate() {
            ensure(
                lane.used == (f.n - (j << f.b)).min(1 << f.b),
                "incomplete block",
            )?;
        }
        Ok(self.value)
    }
}

fn column_squares<const TRACE: bool>(f: &Frame<'_>, reads: &mut Reads) -> Result<u128> {
    let mut at = 0;
    let mut sum = 0u128;
    f.ends.scan::<TRACE>(reads, |_, end| {
        ensure(end > at && end <= f.n as u64, "bad E in uniform frame")?;
        let d = (end - at) as u128;
        sum = sum
            .checked_add(d.checked_mul(d).ok_or("square overflow")?)
            .ok_or("mass overflow")?;
        at = end;
        Ok(())
    })?;
    ensure(at == f.n as u64, "wrong E extent")?;
    Ok(sum)
}

pub(crate) fn execute<const TRACE: bool>(
    f: &Frame<'_>,
    policy: Policy,
    cost: &mut Cost,
) -> Result<u128> {
    let (policy, width) = policy.plan(f.n, f.g, f.b);
    let guard = policy.guards();
    let runs = Runs::build::<TRACE>(f, guard, policy.packed_subjects(), cost)?;
    if guard {
        if f.g == f.n {
            if TRACE {
                cost.singleton_frame = f.n;
            }
            return Ok(runs.total());
        }
        if let Some(d) = runs.uniform() {
            if TRACE {
                cost.regular_frame = f.n;
            }
            let weight = if policy.packed_ends() {
                postings::squares::<TRACE>(f, cost)?
            } else {
                column_squares::<TRACE>(f, &mut cost.e)?
            };
            return weight
                .checked_mul(d as u128)
                .ok_or_else(|| "frame overflow".into());
        }
    }
    let beta = match policy {
        Policy::Scan => 0,
        Policy::Ones
        | Policy::Guard
        | Policy::Subjects
        | Policy::Ends
        | Policy::Hist
        | Policy::Stream
        | Policy::Anchors
        | Policy::Joint => 1,
        Policy::Mode | Policy::Combined => pivot::<TRACE>(f, cost)?,
        _ => return Err("unresolved lane policy".into()),
    };
    let mut sum = Sum {
        f,
        runs: &runs,
        beta,
        value: runs
            .total()
            .checked_mul(beta as u128)
            .ok_or("base overflow")?,
        lanes: filled(f.q, Lane::empty())?,
        guarded: guard,
    };
    if TRACE {
        cost.beta = beta;
        cost.lane_bytes = sum.lanes.capacity() * size_of::<Lane>();
    }
    match policy {
        Policy::Ends => postings::feed::<TRACE, true, false, false, 0>(&mut sum, cost)?,
        Policy::Hist => postings::feed::<TRACE, false, true, false, 0>(&mut sum, cost)?,
        Policy::Stream => postings::feed::<TRACE, true, true, false, 0>(&mut sum, cost)?,
        Policy::Anchors => postings::feed::<TRACE, false, false, true, 0>(&mut sum, cost)?,
        Policy::Joint => match width {
            0 => postings::feed::<TRACE, true, true, true, 0>(&mut sum, cost)?,
            256 => postings::feed::<TRACE, true, true, true, 256>(&mut sum, cost)?,
            2048 => postings::feed::<TRACE, true, true, true, 2048>(&mut sum, cost)?,
            _ => return Err("unknown stage width".into()),
        },
        _ => scalar_feed::<TRACE>(&mut sum, cost)?,
    }
    sum.finish()
}

fn scalar_feed<const TRACE: bool>(sum: &mut Sum<'_, '_>, cost: &mut Cost) -> Result<()> {
    let f = sum.f;
    let mut at = 0;
    let mut h = Histogram::new(f);
    // Keep the costs of the optional pivot pass and the E scan additive.
    let mut ends = std::mem::take(&mut cost.e);
    let mut hist = Reads::default();
    f.ends.scan::<TRACE>(&mut ends, |_, end| {
        ensure(at < end && end <= f.n as u64, "invalid E")?;
        let degree = end - at;
        at = end;
        h.visit::<TRACE, false>(degree as usize, &mut hist, |j, count| {
            sum.visit::<TRACE>(degree, j, count, cost)
        })
    })?;
    ensure(at == f.n as u64, "short E")?;
    h.finish()?;
    if TRACE {
        ensure(
            hist.span == f.histogram.len() as u64,
            "histogram accounting",
        )?;
        cost.h = hist;
        cost.e = ends;
    }
    Ok(())
}
