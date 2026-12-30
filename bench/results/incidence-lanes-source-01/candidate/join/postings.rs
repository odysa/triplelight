//! Consume E once. A suffix of consecutive singleton columns can be
//! deferred until a certified sample cut is known. Only staged policies buffer weights.
use super::{Sum, stage::Stage};
use crate::{
    Cost, Result, ensure,
    histogram::Histogram,
    stream::{Register, Span},
    wire::{Frame, Reads},
};

#[inline]
fn checked_degree(span: Span, prev: &mut u64, n: usize) -> Result<u64> {
    ensure(
        span.head > *prev && (span.len == 1 || span.rises) && span.tail() <= n as u64,
        "invalid E span",
    )?;
    let degree = span.head - *prev;
    *prev = span.tail();
    Ok(degree)
}

pub(super) fn squares<const TRACE: bool>(f: &Frame<'_>, cost: &mut Cost) -> Result<u128> {
    let mut prev = 0;
    let mut sum = 0u128;
    f.ends
        .stream::<TRACE>(&mut cost.e, &mut cost.e_fast, |span| {
            let d = u128::from(checked_degree(span, &mut prev, f.n)?);
            // E is strictly increasing. A nontrivial span contains exactly
            // one arbitrary first degree and len−1 unit differences.
            sum += d * d + (span.len - 1) as u128;
            Ok(())
        })?;
    ensure(prev == f.n as u64, "incomplete E span")?;
    Ok(sum)
}

struct Progress<'a, const W: usize> {
    stage: Stage<W>,
    hist: Histogram<'a>,
    reads: Reads,
    tail: usize,
    sample_end: usize,
    previous: u64,
}

impl<const W: usize> Progress<'_, W> {
    #[inline]
    fn consume<const TRACE: bool, const FAST: bool>(
        &mut self,
        sum: &mut Sum<'_, '_>,
        d: u64,
        cost: &mut Cost,
    ) -> Result<()> {
        self.hist
            .visit::<TRACE, FAST>(d as usize, &mut self.reads, |j, c| {
                if W == 0 {
                    sum.visit::<TRACE>(d, j, c, cost)
                } else {
                    self.stage.visit::<TRACE>(sum, d, j, c, cost)
                }
            })
    }

    /// The original I layout records cumulative counts at group cuts.
    /// Advance each lane exactly once and leave its inverse cache intact.
    fn jump<const TRACE: bool>(
        &mut self,
        sum: &mut Sum<'_, '_>,
        x: usize,
        z: usize,
        cost: &mut Cost,
    ) -> Result<()> {
        let f = sum.f;
        let terminal = z == f.g;
        let width = f.b + 1;
        let mut first = 0;
        let expected = if terminal {
            f.histogram_bits
        } else {
            let index = z / f.stride - 1;
            first = index * f.q * width;
            if TRACE {
                let end = (first + f.q * width).div_ceil(64);
                cost.a_fetches += 1;
                cost.a_span += 1 + (end - self.sample_end.max(first / 64)) as u64;
                self.sample_end = end;
            }
            f.walk[index] as usize
        };
        self.hist.jump(z - x, expected)?;
        let mut sample = Register::empty();
        let mut added = 0;
        for j in 0..sum.lanes.len() {
            let used = sum.lanes[j].used;
            let limit = (f.n - (j << f.b)).min(1 << f.b);
            let target = if terminal {
                limit
            } else {
                sample.bits::<TRACE>(f.samples, first + j * width, width, &mut cost.a_fetches)
                    as usize
            };
            ensure(used <= target && target <= limit, "invalid sample advance")?;
            added += target - used;
            if W == 0 {
                sum.lanes[j].used = target;
            } else if used != target {
                self.stage.append::<TRACE>(sum, j, target - used, 0, cost)?;
            }
        }
        ensure(added == z - x, "inconsistent sample mass")?;
        if TRACE {
            cost.cells += added;
            cost.equal += added;
            cost.skipped_ones += added as u64;
            cost.skipped_groups += (z.div_ceil(f.stride) - x / f.stride) as u64;
        }
        Ok(())
    }

    fn flush<const TRACE: bool, const FAST: bool>(
        &mut self,
        sum: &mut Sum<'_, '_>,
        y: usize,
        cost: &mut Cost,
    ) -> Result<()> {
        let f = sum.f;
        let x = y - self.tail;
        if f.q > 1 {
            let z = if y == f.g { y } else { y / f.stride * f.stride };
            let code = (f.q - 1).ilog2() as usize + 2;
            let budget = 64 * (2 + (f.q * (f.b + 1)).div_ceil(64));
            if z > x && (z == f.g || (z - x) * code >= budget) {
                self.jump::<TRACE>(sum, x, z, cost)?;
                self.tail -= z - x;
            }
        }
        for _ in 0..self.tail {
            self.consume::<TRACE, FAST>(sum, 1, cost)?;
        }
        self.tail = 0;
        Ok(())
    }

    #[inline]
    fn offer<const TRACE: bool, const FAST: bool, const SKIP: bool>(
        &mut self,
        sum: &mut Sum<'_, '_>,
        span: Span,
        cost: &mut Cost,
    ) -> Result<()> {
        let d = checked_degree(span, &mut self.previous, sum.f.n)?;
        if SKIP && d == 1 {
            self.tail += span.len;
            return Ok(());
        }
        if SKIP && self.tail != 0 {
            self.flush::<TRACE, FAST>(sum, span.first, cost)?;
        }
        self.consume::<TRACE, FAST>(sum, d, cost)?;
        if SKIP {
            self.tail = span.len - 1;
        } else {
            for _ in 1..span.len {
                self.consume::<TRACE, FAST>(sum, 1, cost)?;
            }
        }
        Ok(())
    }
}

pub(super) fn feed<
    const TRACE: bool,
    const ENDS: bool,
    const FAST: bool,
    const SKIP: bool,
    const W: usize,
>(
    sum: &mut Sum<'_, '_>,
    cost: &mut Cost,
) -> Result<()> {
    let f = sum.f;
    ensure(!SKIP || sum.beta == 1, "anchor needs unit baseline")?;
    ensure(
        W == 0 || (SKIP && sum.guarded && sum.beta == 1),
        "stage needs guarded unit baseline",
    )?;
    let mut ends = Reads::default();
    let mut fast = 0;
    let mut progress = Progress {
        stage: Stage::<W>::open::<TRACE>(f.q, cost)?,
        hist: Histogram::new(f),
        reads: Reads::default(),
        tail: 0,
        sample_end: 0,
        previous: 0,
    };
    if ENDS {
        f.ends.stream::<TRACE>(&mut ends, &mut fast, |span| {
            progress.offer::<TRACE, FAST, SKIP>(sum, span, cost)
        })?;
    } else {
        f.ends.scan::<TRACE>(&mut ends, |first, head| {
            let span = Span {
                first,
                head,
                len: 1,
                rises: false,
            };
            progress.offer::<TRACE, FAST, SKIP>(sum, span, cost)
        })?;
    }
    ensure(progress.previous == f.n as u64, "short posting stream")?;
    if SKIP && progress.tail > 0 {
        progress.flush::<TRACE, FAST>(sum, f.g, cost)?;
    }
    progress.hist.finish()?;
    progress.stage.finish::<TRACE>(sum, cost)?;
    if TRACE {
        cost.h = progress.reads;
        cost.e = ends;
        cost.e_fast = fast;
    }
    Ok(())
}
