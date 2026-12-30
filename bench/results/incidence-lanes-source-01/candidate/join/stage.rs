//! A private stripe per inverse block. The histogram remains ordered by
//! object. Each stripe is drained in its original posting order, but now
//! a burst touches only one block of the degree index.
use super::Sum;
use crate::{Cost, Result, ensure, filled};

pub(super) struct Stage<const W: usize> {
    slots: Vec<u32>,
}

impl<const W: usize> Stage<W> {
    pub(super) fn open<const TRACE: bool>(q: usize, cost: &mut Cost) -> Result<Self> {
        if W == 0 {
            return Ok(Self { slots: Vec::new() });
        }
        let n = q.checked_mul(W).ok_or("stage geometry overflow")?;
        ensure(n <= (16 << 20) / size_of::<u32>(), "stage cap")?;
        let slots = filled(n, 0u32)?;
        ensure(slots.capacity() == n, "stage capacity")?;
        if TRACE {
            cost.stage_width = W;
            cost.stage_bytes = n * size_of::<u32>();
        }
        Ok(Self { slots })
    }

    // Keep one slot per position, even for resolved contributions. A zero
    // slot advances the inverse ordinal without reading any inverse word.
    #[inline]
    pub(super) fn visit<const TRACE: bool>(
        &mut self,
        sum: &mut Sum<'_, '_>,
        d: u64,
        j: usize,
        count: usize,
        cost: &mut Cost,
    ) -> Result<()> {
        let f = sum.f;
        let len = (f.n - (j << f.b)).min(1 << f.b);
        ensure(count <= len - sum.lanes[j].used, "block overfill")?;
        if TRACE {
            cost.cells += 1;
        }
        let delta = if d == 1 {
            if TRACE {
                cost.equal += count;
            }
            0
        } else if let Some((weight, complete)) = sum.runs.block(j).known(count)? {
            if TRACE {
                if complete {
                    cost.complete += count;
                } else {
                    cost.uniform += count;
                }
            }
            // Catalog validates n <= 300M. Both factors are bounded, and
            // the product and sum fit u128 even for a corrupt inverse.
            sum.value += u128::from(d - 1) * u128::from(weight);
            0
        } else {
            if TRACE {
                cost.fields += count;
            }
            // checked_degree proves 1 <= d <= n.
            (d - 1) as u32
        };
        self.append::<TRACE>(sum, j, count, delta, cost)
    }

    // The caller checks block bounds, including the sample cut on jumps.
    // used is also the write cursor. No separate staging directory is live.
    #[inline]
    pub(super) fn append<const TRACE: bool>(
        &mut self,
        sum: &mut Sum<'_, '_>,
        j: usize,
        count: usize,
        delta: u32,
        cost: &mut Cost,
    ) -> Result<()> {
        let mut a = sum.lanes[j].used;
        let end = a + count;
        sum.lanes[j].used = end;
        if TRACE {
            cost.stage_items += count;
            cost.stage_writes += count;
        }
        let width = W.max(1);
        // A singleton histogram cell is common even in long postings.
        if count == 1 {
            let slot = a % width;
            self.slots[j * width + slot] = delta;
            if slot + 1 == width {
                self.drain::<TRACE>(sum, j, end, width, cost)?;
            }
            return Ok(());
        }
        while a < end {
            let slot = a % width;
            let len = (width - slot).min(end - a);
            let at = j * width + slot;
            self.slots[at..at + len].fill(delta);
            a += len;
            if slot + len == width {
                self.drain::<TRACE>(sum, j, a, width, cost)?;
            }
        }
        Ok(())
    }

    fn drain<const TRACE: bool>(
        &self,
        sum: &mut Sum<'_, '_>,
        j: usize,
        end: usize,
        count: usize,
        cost: &mut Cost,
    ) -> Result<()> {
        let f = sum.f;
        let first = j << f.b;
        let len = (f.n - first).min(1 << f.b);
        let lane = &mut sum.lanes[j];
        let orders = first + end - count;
        let slots = &self.slots[j * W..][..count];
        if TRACE {
            cost.stage_batches += 1;
            cost.stage_reads += count;
        }
        let mut correction = 0u128;
        for (k, &delta) in slots.iter().enumerate() {
            if delta == 0 {
                continue;
            }
            let local = lane.lookup::<TRACE>(f, orders + k, cost);
            ensure(local < len, "bad inverse slot")?;
            let degree = sum.runs.at::<TRACE>(first + local, cost);
            // (n - 1) * n fits u64. Use u128 across the whole batch.
            correction += u128::from(u64::from(delta) * degree);
        }
        sum.value += correction;
        Ok(())
    }

    pub(super) fn finish<const TRACE: bool>(
        &self,
        sum: &mut Sum<'_, '_>,
        cost: &mut Cost,
    ) -> Result<()> {
        if W == 0 {
            return Ok(());
        }
        for j in 0..sum.f.q {
            let end = sum.lanes[j].used;
            let tail = end % W.max(1);
            if tail != 0 {
                self.drain::<TRACE>(sum, j, end, tail, cost)?;
            }
        }
        if TRACE {
            cost.stage_reuse = (cost.fields + cost.straddles)
                .checked_sub(cost.inverse_words)
                .ok_or("stage inverse accounting")?;
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests;
