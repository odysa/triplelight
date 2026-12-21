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
struct Policy {
    multiple: u64,
    trace: bool,
}

fn configured() -> Option<Policy> {
    static SETTING: OnceLock<Option<Policy>> = OnceLock::new();
    *SETTING.get_or_init(|| {
        let multiple = match std::env::var("TL_PACKED_FETCH").as_deref() {
            Ok("exact") => 1,
            Ok("twice") => 2,
            Ok("quad") => 4,
            _ => return None,
        };
        Some(Policy {
            multiple,
            trace: std::env::var_os("TL_PACKED_TRACE").is_some(),
        })
    })
}

struct Frame {
    rank: usize,
    start: usize,
    last: bool,
}

/// Selected windows never overlap. At most one Frame per selected
/// block remains live with the read buffer. The pricing queue dies
/// first, and fits in the same allowance as that buffer.
pub(super) fn staged_bytes(prefix_blocks: usize) -> usize {
    const _: () = assert!(MAX_FRAMES * size_of::<Candidate>() <= READ_BYTES);
    if configured().is_some() {
        prefix_blocks.min(MAX_FRAMES) * size_of::<Frame>()
    } else {
        0
    }
}

type Candidate = ((i128, usize), usize);
const _: () = assert!(size_of::<Frame>() + size_of::<Candidate>() <= 72);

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
    fn partition(&mut self, blocks: &[BlockMeta], limit: u64, price: u64) {
        let mut frontier = VecDeque::<Candidate>::with_capacity(self.frames.len());
        let mut score = 0i128;
        let mut calls = 0usize;
        for i in 0..self.frames.len() {
            let meta = blocks[self.frames[i].rank];
            let end = meta.offset + u64::from(meta.length);
            let candidate = (score - i128::from(meta.offset), calls);
            while frontier.back().is_some_and(|&(key, _)| key >= candidate) {
                frontier.pop_back();
            }
            frontier.push_back((candidate, i));
            let ((best, previous), start) = loop {
                let &(key, j) = frontier.front().unwrap();
                if end - blocks[self.frames[j].rank].offset <= limit {
                    break (key, j);
                }
                frontier.pop_front();
            };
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
    }

    fn groups(&self) -> impl Iterator<Item = &[Frame]> {
        self.frames.split_inclusive(|f| f.last)
    }
}

/// Return false before the first callback when this batch should
/// follow the ordinary reader. The caller owns files and integrity.
pub(super) fn grouped(
    blocks: &[BlockMeta],
    windows: &[Range<usize>],
    load: impl FnMut(u64, &mut [u8]) -> io::Result<()>,
    visit: impl FnMut(usize, &[u8]) -> io::Result<()>,
) -> io::Result<bool> {
    // The same policy owns the estimate and the grouping decision.
    let Some(policy) = configured().filter(|_| windows.len() > 1) else {
        return Ok(false);
    };
    read(blocks, windows, policy, load, visit)
}

fn read(
    blocks: &[BlockMeta],
    windows: &[Range<usize>],
    policy: Policy,
    mut load: impl FnMut(u64, &mut [u8]) -> io::Result<()>,
    mut visit: impl FnMut(usize, &[u8]) -> io::Result<()>,
) -> io::Result<bool> {
    let Some(mut plan) = Plan::collect(blocks, windows, READ_BYTES as u64) else {
        return Ok(false);
    };
    let price = plan.price(policy.multiple);
    plan.partition(blocks, READ_BYTES as u64, price);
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
                        plan.partition(&blocks, limit, price);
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
        for multiple in [1, 2, 4] {
            let policy = Policy {
                multiple,
                trace: false,
            };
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
