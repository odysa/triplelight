//! Partition requested ascending frames into bounded positional reads.
//! The reader validates only the requested frames, exactly as in separate
//! reads. No prefetched gap becomes a cache entry or a query input.

use super::READ_BYTES;
use crate::disk_index::BlockMeta;
use std::{collections::VecDeque, io, ops::Range, sync::OnceLock};

// A 1,024-word source batch can request up to two target frames per
// word. A wider sweep falls back before any callback or allocation.
const MAX_FRAMES: usize = 2_048;
const MAX_PRICE: u64 = 4096;

#[derive(Clone, Copy)]
pub(super) struct Policy {
    multiple: u64,
    trace: bool,
    bounded: bool,
}

pub(super) fn configured() -> Option<Policy> {
    static SETTING: OnceLock<Option<Policy>> = OnceLock::new();
    *SETTING.get_or_init(|| {
        let multiple = match std::env::var("TL_PACKED_FETCH").as_deref() {
            Ok("exact") => 1,
            Ok("twice") => 2,
            Ok("quad") => 4,
            _ => return None,
        };
        let bounded = match std::env::var("TL_PACKED_FETCH_FRONTIER").as_deref() {
            Err(std::env::VarError::NotPresent) => false,
            Ok("bounded") => true,
            _ => return None,
        };
        Some(Policy {
            multiple,
            bounded,
            trace: std::env::var_os("TL_PACKED_TRACE").is_some(),
        })
    })
}

struct Frame {
    rank: usize,
    start: usize,
    last: bool,
}

type Candidate = ((i128, usize), usize);
const _: () = assert!(size_of::<Frame>() + size_of::<Candidate>() <= 72);

// The reservation and monotone order are one invariant. In particular,
// pushing a live start must never trigger an unbudgeted reallocation.
struct Frontier {
    entries: VecDeque<Candidate>,
    slots: usize,
}

impl Frontier {
    /// The live keys span at most price + 1 integer scores. Across the
    /// deque the prior call count increases at most once, allowing one
    /// extra key on a tie, including the append before expiry.
    fn reserve(count: usize, price: u64, bounded: bool) -> Option<Self> {
        let mut slots = count;
        let entries = if bounded {
            slots = slots.min(usize::try_from(price).ok()?.checked_add(2)?);
            let mut queue = VecDeque::new();
            queue.try_reserve_exact(slots).ok()?;
            queue
        } else {
            VecDeque::with_capacity(slots)
        };
        Some(Self { entries, slots })
    }

    /// Discard older dominated keys, then return the cheapest start
    /// whose requested byte range still fits the caller's read cap.
    fn choose(&mut self, next: Candidate, fits: impl Fn(usize) -> bool) -> Option<Candidate> {
        while self.entries.back().is_some_and(|&(key, _)| key >= next.0) {
            self.entries.pop_back();
        }
        if self.entries.len() == self.slots {
            return None;
        }
        self.entries.push_back(next);
        while let Some(&best) = self.entries.front() {
            if fits(best.1) {
                return Some(best);
            }
            self.entries.pop_front();
        }
        None
    }
}

struct Plan {
    frames: Vec<Frame>,
    payload: u64,
    exact_reads: usize,
}

impl Plan {
    /// Exclude projected and nonmonotonic orders. If omitted the caller
    /// retains the ordinary per-window path and its checks.
    fn collect(blocks: &[BlockMeta], windows: &[Range<usize>], limit: u64) -> Option<Self> {
        let count = windows
            .iter()
            .try_fold(0usize, |sum, r| sum.checked_add(r.len()))?;
        if count == 0 || count > MAX_FRAMES {
            return None;
        }
        let mut frames = Vec::with_capacity(count);
        let (mut payload, mut exact_reads, mut start, mut end) = (0, 0, 0, 0);
        for rank in windows.iter().cloned().flatten() {
            let meta = blocks.get(rank)?;
            let len = u64::from(meta.length);
            if meta.offset < end || len > limit {
                return None;
            }
            let next = meta.offset.checked_add(len)?;
            if frames.is_empty() || meta.offset != end || next - start > limit {
                exact_reads += 1;
                start = meta.offset;
            }
            end = next;
            payload += len;
            frames.push(Frame {
                rank,
                start: 0,
                last: false,
            });
        }
        Some(Self {
            frames,
            payload,
            exact_reads,
        })
    }

    fn price(&self, multiple: u64) -> u64 {
        let saved = self.exact_reads.saturating_sub(1) as u64;
        ((multiple - 1) * self.payload)
            .checked_div(saved)
            .unwrap_or(0)
            .min(MAX_PRICE)
    }

    /// Minimize bytes + price * reads, breaking ties toward fewer reads.
    /// Each possible left endpoint enters and leaves the deque once.
    fn partition(
        &mut self,
        blocks: &[BlockMeta],
        limit: u64,
        price: u64,
        bounded: bool,
    ) -> Option<usize> {
        let mut frontier = Frontier::reserve(self.frames.len(), price, bounded)?;
        let mut score = 0i128;
        let mut calls = 0usize;
        for i in 0..self.frames.len() {
            let meta = blocks[self.frames[i].rank];
            let end = meta.offset + u64::from(meta.length);
            let candidate = (score - i128::from(meta.offset), calls);
            let ((best, previous), start) = frontier.choose((candidate, i), |j| {
                end - blocks[self.frames[j].rank].offset <= limit
            })?;
            self.frames[i].start = start;
            score = best + i128::from(end) + i128::from(price);
            calls = previous + 1;
        }
        let mut stop = self.frames.len();
        while stop > 0 {
            let tail = &mut self.frames[stop - 1];
            tail.last = true;
            stop = tail.start;
        }
        Some(frontier.slots)
    }

    fn groups(&self) -> impl Iterator<Item = &[Frame]> {
        self.frames.split_inclusive(|f| f.last)
    }
}

/// Return false before the first callback when this batch should
/// follow the ordinary reader. The caller owns files and integrity.
pub(super) fn read(
    blocks: &[BlockMeta],
    windows: &[Range<usize>],
    policy: Option<Policy>,
    mut load: impl FnMut(u64, &mut [u8]) -> io::Result<()>,
    mut visit: impl FnMut(usize, &[u8]) -> io::Result<()>,
) -> io::Result<bool> {
    let Some(policy) = policy.filter(|_| windows.len() > 1) else {
        return Ok(false);
    };
    let Some(mut plan) = Plan::collect(blocks, windows, READ_BYTES as u64) else {
        return Ok(false);
    };
    let price = plan.price(policy.multiple);
    let Some(slots) = plan.partition(blocks, READ_BYTES as u64, price, policy.bounded) else {
        return Ok(false);
    };
    let mut buffer = Vec::with_capacity(READ_BYTES);
    let (mut fetched, mut calls) = (0, 0usize);
    for group in plan.groups() {
        let first = blocks[group[0].rank];
        let last = blocks[group.last().unwrap().rank];
        let len = (last.offset + u64::from(last.length) - first.offset) as usize;
        if len > buffer.len() {
            buffer.resize(len, 0);
        }
        load(first.offset, &mut buffer[..len])?;
        calls += 1;
        fetched += len as u64;
        for f in group {
            let meta = blocks[f.rank];
            let start = (meta.offset - first.offset) as usize;
            visit(f.rank, &buffer[start..start + meta.length as usize])?;
        }
    }
    if policy.trace {
        if policy.bounded {
            eprintln!(
                "fetch_frontier slots={slots} candidate_bytes={}",
                slots * size_of::<Candidate>()
            );
        }
        eprintln!(
            "packed_fetch multiple={} requested={} payload={} contiguous={} calls={calls} fetched={fetched} price={price}",
            policy.multiple,
            plan.frames.len(),
            plan.payload,
            plan.exact_reads
        );
    }
    Ok(true)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        disk_index::{BLOCK_ROWS, DiskIndex, IndexVersion, write_index_format},
        model::TermId,
    };
    use std::{fs, io::ErrorKind, os::unix::fs::FileExt};

    fn score(blocks: &[BlockMeta], plan: &Plan, price: u64, limit: u64) -> (u64, usize) {
        let mut cost = 0;
        let mut calls = 0;
        for group in plan.groups() {
            let begin = blocks[group[0].rank].offset;
            let last = blocks[group.last().unwrap().rank];
            let n = last.offset + u64::from(last.length) - begin;
            assert!(n <= limit);
            cost += n + price;
            calls += 1;
        }
        (cost, calls)
    }

    #[test]
    fn partition_matches_all_cut_sets_and_retains_byte_cap() {
        // Exhaust every nonempty subset, including clipped ends, over
        // near-zero and near-maximum 64-bit file offsets.
        for start in [24, u64::MAX - 1000] {
            let mut offset = start;
            let mut blocks = Vec::new();
            for length in [1, 3, 2, 5, 2, 2, 4, 1, 3, 4] {
                blocks.push(BlockMeta {
                    offset,
                    length,
                    checksum: 0,
                });
                offset += u64::from(length);
            }
            for mask in 1..1 << blocks.len() {
                let windows = (0..blocks.len())
                    .filter(|&r| mask & (1 << r) != 0)
                    .map(|r| r..r + 1)
                    .collect::<Vec<_>>();
                for limit in [5, 8, 13, 64] {
                    for factor in [1, 2, 4] {
                        let mut plan = Plan::collect(&blocks, &windows, limit).unwrap();
                        let price = plan.price(factor);
                        assert_eq!(
                            plan.partition(&blocks, limit, price, false),
                            Some(windows.len())
                        );
                        let mut bounded = Plan::collect(&blocks, &windows, limit).unwrap();
                        let expected = windows.len().min(price as usize + 2);
                        assert_eq!(
                            bounded.partition(&blocks, limit, price, true),
                            Some(expected)
                        );
                        let step = |f: &Frame| (f.rank, f.start, f.last);
                        assert!(
                            bounded
                                .frames
                                .iter()
                                .map(step)
                                .eq(plan.frames.iter().map(step))
                        );
                        let actual = score(&blocks, &plan, price, limit);
                        let (weighted, calls) = actual;
                        assert!(calls <= plan.exact_reads);
                        assert!(weighted - price * calls as u64 <= plan.payload * factor);
                        let mut best = (u64::MAX, usize::MAX);
                        'choice: for cuts in 0..1 << (windows.len() - 1) {
                            let mut from = blocks[windows[0].start].offset;
                            let mut total = 0;
                            let mut reads = 0;
                            for (j, w) in windows.iter().enumerate() {
                                let meta = blocks[w.start];
                                if j > 0 && cuts & (1 << (j - 1)) != 0 {
                                    from = meta.offset;
                                }
                                let len = meta.offset + u64::from(meta.length) - from;
                                if len > limit {
                                    continue 'choice;
                                }
                                if cuts & (1 << j) != 0 || j + 1 == windows.len() {
                                    total += len + price;
                                    reads += 1;
                                }
                            }
                            best = best.min((total, reads));
                        }
                        assert_eq!(actual, best);
                    }
                }
            }
        }
    }

    #[test]
    fn full_batch_preserves_reads_and_emits_only_requested_frames() {
        let mut file = vec![0; 24];
        let blocks = (0..3 * MAX_FRAMES / 2)
            .map(|rank| {
                let length = 27 + (37 * rank % 257);
                let offset = file.len();
                file.resize(offset + length, rank as u8);
                BlockMeta {
                    offset: offset as u64,
                    length: length as u32,
                    checksum: 0,
                }
            })
            .collect::<Vec<_>>();
        let windows = (0..blocks.len())
            .step_by(3)
            .map(|i| i..i + 2)
            .collect::<Vec<_>>();
        for multiple in [1, 2, 4] {
            let [ordinary, limited] = [false, true].map(|bounded| {
                let policy = Some(Policy {
                    multiple,
                    bounded,
                    trace: true,
                });
                let mut reads = Vec::new();
                let mut expected = windows.iter().cloned().flatten();
                let answered = read(
                    &blocks,
                    &windows,
                    policy,
                    |offset, target| {
                        let start = offset as usize;
                        let range = start..start + target.len();
                        assert!(target.len() <= READ_BYTES);
                        target.copy_from_slice(&file[range.clone()]);
                        reads.push(range);
                        Ok(())
                    },
                    |rank, bytes| {
                        assert_eq!(Some(rank), expected.next());
                        assert_eq!(bytes.len(), blocks[rank].length as usize);
                        assert!(bytes.iter().all(|&byte| byte == rank as u8));
                        Ok(())
                    },
                )
                .unwrap();
                assert!(answered && expected.next().is_none());
                reads
            });
            assert_eq!(ordinary, limited);
        }
    }

    #[test]
    fn bounded_planning_handles_price_ties_and_declines_overflow() {
        // Exercise a deliberately inconsistent admission directly. Even
        // when the caller promises one frame but offers two, no growth.
        let mut one = Frontier::reserve(1, 0, true).unwrap();
        let first = ((0, 0), 0);
        assert_eq!(one.choose(first, |_| true), Some(first));
        assert_eq!(one.choose(((0, 1), 1), |_| true), None);
        for price in [0u64, 1, 2, 64, 256] {
            let mut offset = 24;
            let mut blocks = Vec::new();
            for gap in (0..=price + 1).rev() {
                blocks.push(BlockMeta {
                    offset,
                    length: 1,
                    checksum: 0,
                });
                offset += 1 + gap.saturating_sub(1);
            }
            let windows = (0..blocks.len()).map(|i| i..i + 1).collect::<Vec<_>>();
            let mut plan = Plan::collect(&blocks, &windows, offset).unwrap();
            assert_eq!(plan.partition(&blocks, offset, u64::MAX, true), None);
            assert_eq!(
                plan.partition(&blocks, offset, price, true),
                Some(blocks.len())
            );
            assert_eq!(plan.groups().count(), 1);

            // The complete span exceeds the cap by one. The first start
            // expires only *after* inserting the last tied candidate.
            let limit = offset - 25;
            let mut plan = Plan::collect(&blocks, &windows, limit).unwrap();
            assert_eq!(
                plan.partition(&blocks, limit, price, true),
                Some(blocks.len())
            );
            assert_eq!(plan.groups().count(), 2);
        }
    }

    #[test]
    fn invalid_or_unbounded_requests_decline_before_allocating_a_plan() {
        let blocks = vec![
            BlockMeta {
                offset: 24,
                length: 4,
                checksum: 0,
            },
            BlockMeta {
                offset: 21,
                length: 3,
                checksum: 0,
            },
        ];
        for requests in [
            [0..1, 1..MAX_FRAMES + 1],
            [0..1, 1..2],
            [1..2, 2..3],
            [0..1, 0..1],
            [0..0, 2..2],
        ] {
            assert!(Plan::collect(&blocks, &requests, 256).is_none());
        }
    }

    #[test]
    fn skipped_corruption_does_not_enter_results_but_requested_corruption_fails() {
        let path = std::env::temp_dir().join(format!("rdf-fetch-{}", std::process::id()));
        let rows = BLOCK_ROWS * 4 + 17;
        let mut original = Vec::new();
        write_index_format(
            &mut original,
            rows,
            (1..=rows).map(|i| Ok([TermId(1), TermId(2), TermId(i)])),
            IndexVersion::V5(crate::block_codec::Packing::Standard),
        )
        .unwrap();
        let windows = [0..1, 2..3, 4..5];
        fs::write(&path, &original).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        let load = |offset, buf: &mut [u8]| index.file.read_exact_at(buf, offset);
        for (multiple, bounded) in [1, 2, 4].into_iter().flat_map(|m| [(m, false), (m, true)]) {
            let policy = Some(Policy {
                multiple,
                bounded,
                trace: false,
            });
            for bad in 0..5 {
                let mut bytes = original.clone();
                bytes[index.blocks[bad].offset as usize + 5] ^= 1;
                fs::write(&path, bytes).unwrap();
                let mut ranks = vec![];
                let mut decoded = Vec::new();
                let result = read(&index.blocks, &windows, policy, load, |rank, body| {
                    let n = (rows - rank as u64 * BLOCK_ROWS).min(BLOCK_ROWS) as usize;
                    index.decode_checked(rank, n, body, &mut decoded)?;
                    ranks.push(rank);
                    Ok(())
                });
                if bad % 2 == 1 {
                    assert!(result.unwrap());
                    assert_eq!(ranks, [0, 2, 4]);
                } else {
                    assert_eq!(result.unwrap_err().kind(), ErrorKind::InvalidData);
                    assert_eq!(ranks.len(), bad / 2);
                }
            }
            let interrupted = read(&index.blocks, &windows, policy, load, |_, _| {
                Err(ErrorKind::Interrupted.into())
            });
            assert_eq!(interrupted.unwrap_err().kind(), ErrorKind::Interrupted);
            fs::write(&path, &original[..index.blocks[4].offset as usize]).unwrap();
            let short = read(&index.blocks, &windows, policy, load, |_, _| Ok(()));
            assert_eq!(short.unwrap_err().kind(), ErrorKind::UnexpectedEof);
        }
        fs::remove_file(path).unwrap();
    }
}
