//! Share validated frame masks across queries without publishing an incomplete
//! posting. Every live ID has exactly one possible owner frame. Mask bits are
//! meaningful only after that frame's release bit has been acquired.
use super::{
    BATCH_WORDS, Charge, DiskIndex, Key, MIN_ROWS, Mode, Reservation, Residents, Shape, scratch,
    words,
};
use crate::disk_index::{
    BLOCK_ROWS, invalid,
    reader::{TailFrame, TailRange},
};
use std::{
    io,
    ops::Range,
    sync::{
        Arc,
        atomic::{AtomicU64, Ordering},
    },
};

enum Space {
    Cached(Arc<Coverage>),
    Available,
    Full,
}

impl Residents {
    fn coverage(&self, key: Key) -> Space {
        if let Some(hit) = self.partial.iter().flatten().find(|p| p.key == key) {
            Space::Cached(hit.clone())
        } else if self.partial.iter().any(Option::is_none) {
            Space::Available
        } else {
            Space::Full
        }
    }

    fn admit(&mut self, fresh: Arc<Coverage>, generation: u64) -> Option<Arc<Coverage>> {
        if self.generation() != generation {
            return None;
        }
        if let Space::Cached(hit) = self.coverage(fresh.key) {
            return Some(hit);
        }
        let slot = self.partial.iter_mut().find(|p| p.is_none())?;
        *slot = Some(fresh.clone());
        Some(fresh)
    }
}

/// One immutable prefix. A rank bitmap and a dense mask have different
/// origins. Two neighboring frames may contribute to the same mask word.
pub(super) struct Coverage {
    key: Key,
    rows: Range<u64>,
    first: usize,
    base: u64,
    covered: Vec<AtomicU64>,
    masks: Vec<AtomicU64>,
    _charge: Charge,
}

fn zeros(words: usize) -> Option<Vec<AtomicU64>> {
    let mut values = Vec::new();
    values.try_reserve_exact(words).ok()?;
    if values.capacity() != words {
        return None;
    }
    values.resize_with(words, AtomicU64::default);
    Some(values)
}

impl Coverage {
    fn flag(&self, rank: usize) -> (&AtomicU64, u64) {
        let id = rank - self.first;
        (&self.covered[id / 64], 1 << (id % 64))
    }

    fn offset(&self, word: u64) -> Option<usize> {
        word.checked_sub(self.base)
            .and_then(|i| usize::try_from(i).ok())
            .filter(|i| *i < self.masks.len())
    }

    fn publish(
        &self,
        rank: usize,
        frame: TailFrame<'_>,
        staging: &mut Vec<(usize, u64)>,
    ) -> io::Result<()> {
        // The direct decoder can discover an invalid offset *after* yielding
        // some words. Do not let even a single provisional bit escape.
        staging.clear();
        frame.words(|word, bits| {
            let index = self
                .offset(word)
                .ok_or_else(|| invalid("fragment outside dense span"))?;
            if staging.len() >= BLOCK_ROWS as usize {
                return Err(invalid("too many fragment words"));
            }
            staging.push((index, bits));
            Ok(())
        })?;
        for &(index, bits) in staging.iter() {
            self.masks[index].fetch_or(bits, Ordering::Relaxed);
        }
        let (flags, bit) = self.flag(rank);
        flags.fetch_or(bit, Ordering::Release);
        Ok(())
    }
}

/// The cache owns data only. A query binds that data to the exact
/// immutable index that can supply missing ranks, until the query ends.
pub(super) struct Target<'a> {
    index: &'a DiskIndex<3>,
    coverage: Arc<Coverage>,
}

impl DiskIndex<3> {
    /// Never allocate while holding the directory lock or displace a
    /// complete posting to start a speculative partial projection.
    fn admit_coverage(&self, key: Key, rows: &Range<u64>) -> io::Result<Option<Arc<Coverage>>> {
        let Some(pool) = &self.packed else {
            return Ok(None);
        };
        let count = rows.end - rows.start;
        if count < MIN_ROWS
            || !self.supports_lanes()
            || matches!(pool.shape, Shape::Sparse)
            || !matches!(pool.mode, Mode::Reuse | Mode::Full)
        {
            return Ok(None);
        }
        match pool.resident()?.coverage(key) {
            Space::Cached(coverage) => return Ok(Some(coverage)),
            Space::Full => return Ok(None),
            Space::Available => {}
        }
        let (lo, hi) = (self.get(rows.start)?[2], self.get(rows.end - 1)?[2]);
        let Some((base, words)) = words::dense_span(lo, hi, count) else {
            return Ok(None);
        };
        let first = (rows.start / BLOCK_ROWS) as usize;
        let flags = (rows.end.div_ceil(BLOCK_ROWS) as usize - first).div_ceil(64);
        let Some(bytes) = words
            .checked_add(flags)
            .and_then(|n| n.checked_mul(size_of::<AtomicU64>()))
            .and_then(|n| n.checked_add(size_of::<Coverage>() + 64))
        else {
            return Ok(None);
        };
        let Some((charge, generation)) = pool.reserve(bytes, Reservation::Coverage)? else {
            return Ok(None);
        };
        let (Some(covered), Some(masks)) = (zeros(flags), zeros(words)) else {
            return Ok(None);
        };
        let fresh = Arc::new(Coverage {
            key,
            rows: rows.clone(),
            first,
            base,
            covered,
            masks,
            _charge: charge,
        });
        Ok(pool.resident()?.admit(fresh, generation))
    }
}

impl<'a> Target<'a> {
    pub(super) fn open(
        index: &'a DiskIndex<3>,
        key: Key,
        rows: &Range<u64>,
    ) -> io::Result<Option<Self>> {
        Ok(index
            .admit_coverage(key, rows)?
            .map(|coverage| Self { index, coverage }))
    }

    /// Windows are sorted, disjoint and cover every candidate's owner. A
    /// concurrent reader may duplicate a read, but all writes are idempotent.
    /// Never inspect a mask for an ID whose owner is still unknown.
    pub(super) fn restrict(
        &self,
        candidates: &mut Vec<(u64, u64)>,
        windows: &[Range<usize>],
        check: &dyn Fn(),
    ) -> io::Result<(usize, usize)> {
        let data = &self.coverage;
        let mut missing: Vec<Range<usize>> = Vec::new();
        let mut reads = 0;
        for interval in windows {
            for rank in interval.clone() {
                let (flags, bit) = data.flag(rank);
                if flags.load(Ordering::Acquire) & bit == 0 {
                    reads += 1;
                    if let Some(last) = missing.last_mut()
                        && last.end == rank
                    {
                        last.end += 1
                    } else {
                        if missing.is_empty() && scratch::by_role() {
                            // A run of k ranks has at most ceil(k/2)
                            // nonadjacent gaps. Each candidate word covers
                            // at most two consecutive ranks before merging.
                            let slots = windows.iter().map(|r| r.len().div_ceil(2)).sum::<usize>();
                            if slots > BATCH_WORDS {
                                return Err(invalid("excess coverage windows"));
                            }
                            missing.reserve_exact(slots);
                        }
                        missing.push(rank..rank + 1);
                    }
                }
            }
        }
        let mut direct = 0;
        if reads != 0 {
            let mut staging = Vec::with_capacity(BLOCK_ROWS as usize);
            let mut ranks = missing.iter().cloned().flatten();
            direct = self.index.fold_tail(
                data.key,
                TailRange::Filtered(data.rows.clone(), &missing),
                true,
                check,
                |frame| {
                    let rank = ranks.next().ok_or_else(|| invalid("extra fragment"))?;
                    data.publish(rank, frame, &mut staging)
                },
            )?;
            if ranks.next().is_some() {
                return Err(invalid("incomplete fragment read"));
            }
        }
        candidates.retain_mut(|(word, mask)| {
            let Some(i) = data.offset(*word) else {
                return false;
            };
            *mask &= data.masks[i].load(Ordering::Relaxed);
            *mask != 0
        });
        Ok((reads, direct))
    }
}
