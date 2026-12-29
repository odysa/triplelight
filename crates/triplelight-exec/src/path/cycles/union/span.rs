//! Immutable ordered candidate IDs. Each block stores its first ID and
//! packed deviations from a consecutive run. Rank seeks inspect only one
//! block. Neither operation expands a block or allocates.
mod route;
use super::super::{Candidates, slots};
use super::TermId;
use crate::{MemoryBudget, Reservation};
pub(super) use route::Route;
use route::{Builder, Header};

const WORD: usize = u64::BITS as usize;
// Two words per residual bit in a full block. The first ID is separate.
const LANES: usize = 2 * WORD;
const BLOCK: usize = LANES + 1;

struct Block {
    base: TermId,
    header: Header,
    words: Vec<u64>,
}

impl Block {
    fn at(&self, lane: usize) -> TermId {
        if lane == 0 {
            return self.base;
        }
        let w = self.header.width();
        if w == WORD {
            return TermId(self.words[lane - 1]);
        }
        let run = self.base.0 + lane as u64;
        if w == 0 {
            return TermId(run);
        }
        let bit = (lane - 1) * w;
        let (i, shift) = (bit / WORD, bit % WORD);
        let mut d = self.words[i] >> shift;
        if shift + w > WORD {
            d |= self.words[i + 1] << (WORD - shift);
        }
        TermId(run + (d & (u64::MAX >> (WORD - w))))
    }

    fn lower_bound(&self, id: TermId, n: usize) -> usize {
        debug_assert!(self.base <= id);
        if self.header.width() == 0 {
            return (id.0 - self.base.0).min(n as u64) as usize;
        }
        let (mut lo, mut hi) = (0, n);
        while lo < hi {
            let mid = usize::midpoint(lo, hi);
            if self.at(mid) < id {
                lo = mid + 1;
            } else {
                hi = mid;
            }
        }
        lo
    }
}

/// The reservation outlives the directory and every owned word buffer.
pub(super) struct Ids<'a> {
    blocks: Vec<Block>,
    len: usize,
    bytes: u64,
    held: Option<Reservation<'a>>,
}

impl<'a> Ids<'a> {
    /// The producer passes strictly increasing nonzero IDs and propagates
    /// cancellation and refusal. A failed emission poisons even a producer
    /// that accidentally swallows its return value.
    pub(super) fn collect<const ROUTE: bool>(
        budget: Option<&'a MemoryBudget>,
        check: &impl Fn(),
        peak: &mut u64,
        scan: impl FnOnce(&mut dyn FnMut(TermId, Route) -> Option<()>) -> Option<()>,
    ) -> Option<Self> {
        check();
        let mut ids = Self {
            blocks: Vec::new(),
            len: 0,
            bytes: 0,
            held: budget.map(|b| b.try_charge(0)).transpose().ok()?,
        };
        // Keep the current ID in a register. A run with just a final
        // deviation needs no temporary allocation. Earlier deviations
        // form a suffix because no gap can close in a strict stream.
        let mut tail = Vec::new();
        let mut base = TermId(0);
        let mut last = TermId(0);
        let mut valid = true;
        let mut routing = Builder::default();
        scan(&mut |id, route| {
            if !valid || id <= last {
                valid = false;
                return None;
            }
            valid = false;
            let lane = ids.len % BLOCK;
            if ROUTE {
                routing.push(lane, route);
            }
            if lane == 0 {
                check();
                base = id;
            } else if last.0 - base.0 > (lane - 1) as u64 {
                if tail.len() == tail.capacity() {
                    let next = (tail.len() * 2).max(1);
                    let bytes = (next * size_of::<u64>()) as u64;
                    let old = (tail.capacity() * size_of::<u64>()) as u64;
                    ids.reserve(ids.bytes.checked_add(bytes)?, peak)?;
                    let mut larger = slots(next)?;
                    larger.extend_from_slice(&tail);
                    tail = larger;
                    // Release the old reservation only after the old allocation.
                    ids.reserve(ids.bytes.checked_sub(old)?, peak)?;
                }
                tail.push(last.0);
            }
            last = id;
            ids.len = ids.len.checked_add(1)?;
            if lane == LANES {
                ids.append(
                    [base, last],
                    LANES,
                    &tail,
                    std::mem::take(&mut routing),
                    check,
                    peak,
                )?;
                tail.clear();
            }
            valid = true;
            Some(())
        })?;
        check();
        if !valid {
            return None;
        }
        let rest = ids.len % BLOCK;
        if rest != 0 {
            ids.append([base, last], rest - 1, &tail, routing, check, peak)?;
        }
        let scratch = (tail.capacity() * size_of::<u64>()) as u64;
        drop(tail);
        ids.reserve(ids.bytes.checked_sub(scratch)?, peak)?;
        check();
        Some(ids)
    }

    pub(super) fn len(&self) -> usize {
        self.len
    }

    pub(super) fn route(&self, rank: usize) -> Route {
        debug_assert!(rank < self.len);
        let block = rank / BLOCK;
        let n = (self.len - block * BLOCK).min(BLOCK);
        self.blocks[block].header.route(rank % BLOCK, n)
    }

    pub(super) fn bytes(&self) -> u64 {
        self.bytes
    }

    fn reserve(&mut self, total: u64, peak: &mut u64) -> Option<()> {
        if let Some(held) = &mut self.held {
            held.try_resize(total).ok()?;
        }
        self.bytes = total;
        *peak = (*peak).max(total);
        Some(())
    }

    // Charge both directories. Moving a header transfers its word buffer.
    fn grow(&mut self, check: &impl Fn(), peak: &mut u64) -> Option<()> {
        let old = self.blocks.capacity();
        let next = old.checked_mul(2)?.max(1);
        let bytes = |n: usize| (n as u64).checked_mul(size_of::<Block>() as u64);
        self.reserve(self.bytes.checked_add(bytes(next)?)?, peak)?;
        let previous = std::mem::replace(&mut self.blocks, slots(next)?);
        for (i, block) in previous.into_iter().enumerate() {
            if i.is_multiple_of(LANES) {
                check();
            }
            self.blocks.push(block);
        }
        self.reserve(self.bytes.checked_sub(bytes(old)?)?, peak)
    }

    // `n` counts the suffix after the base. Omitted leading lanes have
    // deviation zero. A tie in word count favors direct absolute access.
    fn append(
        &mut self,
        [base, last]: [TermId; 2],
        n: usize,
        tail: &[u64],
        routing: Builder,
        check: &impl Fn(),
        peak: &mut u64,
    ) -> Option<()> {
        if self.blocks.len() == self.blocks.capacity() {
            self.grow(check, peak)?;
        }
        let mut width = WORD - (last.0 - base.0 - n as u64).leading_zeros() as usize;
        let count = (width * n).div_ceil(WORD);
        self.reserve(
            self.bytes.checked_add((count * size_of::<u64>()) as u64)?,
            peak,
        )?;
        let mut words = slots(count)?;
        words.resize(count, 0);
        if n != 0 && count == n {
            width = WORD;
            for (i, word) in words.iter_mut().enumerate() {
                *word = base.0 + i as u64 + 1;
            }
            words[n - tail.len() - 1..n - 1].copy_from_slice(tail);
            words[n - 1] = last.0;
        } else if width != 0 {
            for (j, &id) in tail.iter().chain([&last.0]).enumerate() {
                let lane = n - tail.len() - 1 + j;
                let d = id - base.0 - lane as u64 - 1;
                let bit = lane * width;
                let (i, shift) = (bit / WORD, bit % WORD);
                words[i] |= d << shift;
                if shift + width > WORD {
                    words[i + 1] |= d >> (WORD - shift);
                }
            }
        }
        let header = routing.finish(width, n + 1);
        self.blocks.push(Block {
            base,
            header,
            words,
        });
        Some(())
    }
}

impl Candidates for Ids<'_> {
    fn select(&self, rank: usize) -> Option<TermId> {
        (rank < self.len).then(|| self.blocks[rank / BLOCK].at(rank % BLOCK))
    }

    fn lower_bound(&self, start: usize, id: TermId) -> usize {
        if start >= self.len {
            return self.len;
        }
        let skip = start / BLOCK;
        let end = self.blocks[skip..].partition_point(|b| b.base <= id);
        if end == 0 {
            return start;
        }
        let i = skip + end - 1;
        let first = i * BLOCK;
        let lane = self.blocks[i].lower_bound(id, (self.len - first).min(BLOCK));
        start.max(first + lane)
    }
}

#[cfg(test)]
mod tests;
