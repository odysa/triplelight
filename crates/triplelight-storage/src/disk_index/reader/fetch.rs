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
enum Storage {
    Original,
    Bounded,
    Stream,
    Compact,
}

#[derive(Clone, Copy)]
pub(super) struct Policy {
    multiple: u64,
    trace: bool,
    storage: Storage,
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
        let storage = match std::env::var("TL_PACKED_FETCH_FRONTIER").as_deref() {
            Err(std::env::VarError::NotPresent) => Storage::Original,
            Ok("bounded") => Storage::Bounded,
            Ok("stream") => Storage::Stream,
            Ok("compact") => Storage::Compact,
            _ => return None,
        };
        Some(Policy {
            multiple,
            storage,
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

impl Frame {
    fn at(rank: usize) -> Self {
        Self {
            rank,
            start: 0,
            last: false,
        }
    }
}

#[derive(Default)]
struct Run {
    start: u64,
    end: u64,
    count: usize,
}

impl Run {
    // Admission and streaming must split at exactly the same boundaries.
    fn append(&mut self, offset: u64, end: u64, limit: u64) -> Option<Self> {
        if self.count > 0 && offset == self.end && end - self.start <= limit {
            self.end = end;
            self.count += 1;
            return None;
        }
        let previous = std::mem::replace(
            self,
            Self {
                start: offset,
                end,
                count: 1,
            },
        );
        (previous.count > 0).then_some(previous)
    }
}

// The input was completely validated before issuing the first call.
// At price zero an optimal plan never buys a positive gap. Within each
// contiguous span the longest feasible prefixes also give the *latest*
// starts on lexicographic ties, matching the full predecessor trace.
fn exact_runs<'a>(
    blocks: &'a [BlockMeta],
    windows: &'a [Range<usize>],
    limit: u64,
) -> impl Iterator<Item = Run> + 'a {
    let mut pending = Run::default();
    let mut requests = windows.iter().cloned().flatten();
    std::iter::from_fn(move || {
        for rank in requests.by_ref() {
            let meta = blocks[rank];
            let end = meta.offset + u64::from(meta.length);
            if let Some(complete) = pending.append(meta.offset, end, limit) {
                return Some(complete);
            }
        }
        (pending.count != 0).then(|| std::mem::take(&mut pending))
    })
}

type Candidate = ((i128, usize), usize);
const _: () = assert!(size_of::<Frame>() + size_of::<Candidate>() <= 72);

// A queued predecessor stores a prefix score, prior calls and its
// ordinal *within this batch*. File offsets remain full width. Expanding
// a compact slot consults the immutable request, so order and ties use
// precisely the same signed subtraction in either representation.
trait Slot: Copy {
    fn store(score: i128, calls: usize, ordinal: usize, offset: u64) -> Option<Self>;
    fn expand(self, offset: impl Fn(usize) -> u64) -> Candidate;
}

impl Slot for Candidate {
    fn store(score: i128, calls: usize, ordinal: usize, offset: u64) -> Option<Self> {
        Some(((score - i128::from(offset), calls), ordinal))
    }

    fn expand(self, _: impl Fn(usize) -> u64) -> Candidate {
        self
    }
}

#[derive(Clone, Copy)]
struct Compact {
    score: u32,
    calls: u16,
    ordinal: u16,
}

const _: () = assert!(
    size_of::<Compact>() == 8
        && MAX_FRAMES <= u16::MAX as usize
        && MAX_FRAMES as u64 * (READ_BYTES as u64 + MAX_PRICE) <= u32::MAX as u64
);

impl Slot for Compact {
    fn store(score: i128, calls: usize, ordinal: usize, _: u64) -> Option<Self> {
        Some(Self {
            score: u32::try_from(score).ok()?,
            calls: u16::try_from(calls).ok()?,
            ordinal: u16::try_from(ordinal).ok()?,
        })
    }

    fn expand(self, offset: impl Fn(usize) -> u64) -> Candidate {
        let ordinal = usize::from(self.ordinal);
        let key = i128::from(self.score) - i128::from(offset(ordinal));
        ((key, usize::from(self.calls)), ordinal)
    }
}

// The reservation and monotone order are one invariant. In particular,
// pushing a live start must never trigger an unbudgeted reallocation.
struct Frontier<T> {
    entries: VecDeque<T>,
    slots: usize,
}

impl<T: Slot> Frontier<T> {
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
    fn choose(
        &mut self,
        next: T,
        offset: impl Fn(usize) -> u64 + Copy,
        minimum: u64,
    ) -> Option<Candidate> {
        let key = next.expand(offset).0;
        while self
            .entries
            .back()
            .is_some_and(|v| v.expand(offset).0 >= key)
        {
            self.entries.pop_back();
        }
        if self.entries.len() == self.slots {
            return None;
        }
        self.entries.push_back(next);
        while let Some(&first) = self.entries.front() {
            let best = first.expand(offset);
            if offset(best.1) >= minimum {
                return Some(best);
            }
            self.entries.pop_front();
        }
        None
    }
}

struct Plan {
    frames: Vec<Frame>,
    requested: usize,
    payload: u64,
    exact_reads: usize,
}

impl Plan {
    /// Exclude projected and nonmonotonic orders. If omitted the caller
    /// retains the ordinary per-window path and its checks.
    fn collect(
        blocks: &[BlockMeta],
        windows: &[Range<usize>],
        limit: u64,
        deferred: bool,
    ) -> Option<Self> {
        let count = windows
            .iter()
            .try_fold(0usize, |sum, r| sum.checked_add(r.len()))?;
        if count == 0 || count > MAX_FRAMES {
            return None;
        }
        let mut frames = Vec::with_capacity(if deferred { 0 } else { count });
        let mut pending = Run::default();
        let (mut payload, mut exact_reads) = (0, 1);
        for rank in windows.iter().cloned().flatten() {
            let meta = blocks.get(rank)?;
            let len = u64::from(meta.length);
            if meta.offset < pending.end || len > limit || (deferred && len == 0) {
                return None;
            }
            let next = meta.offset.checked_add(len)?;
            if pending.append(meta.offset, next, limit).is_some() {
                exact_reads += 1;
            }
            payload += len;
            if !deferred {
                frames.push(Frame::at(rank));
            }
        }
        Some(Self {
            frames,
            requested: count,
            payload,
            exact_reads,
        })
    }

    /// Validate every rank before allocation of a deferred plan. A zero
    /// price in stream mode requires neither frames nor predecessors.
    fn prepare(
        blocks: &[BlockMeta],
        windows: &[Range<usize>],
        limit: u64,
        policy: Policy,
    ) -> Option<(Self, u64, usize)> {
        let deferred = matches!(policy.storage, Storage::Stream | Storage::Compact);
        if deferred && limit > READ_BYTES as u64 {
            return None;
        }
        let mut plan = Self::collect(blocks, windows, limit, deferred)?;
        let price = plan.price(policy.multiple);
        if deferred {
            if price == 0 {
                return Some((plan, price, 0));
            }
            plan.frames.try_reserve_exact(plan.requested).ok()?;
            plan.frames
                .extend(windows.iter().cloned().flatten().map(Frame::at));
        }
        let slots = match policy.storage {
            Storage::Compact => plan.partition::<Compact>(blocks, limit, price, true)?,
            Storage::Original => plan.partition::<Candidate>(blocks, limit, price, false)?,
            Storage::Bounded | Storage::Stream => {
                plan.partition::<Candidate>(blocks, limit, price, true)?
            }
        };
        Some((plan, price, slots))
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
    fn partition<T: Slot>(
        &mut self,
        blocks: &[BlockMeta],
        limit: u64,
        price: u64,
        bounded: bool,
    ) -> Option<usize> {
        let mut frontier = Frontier::<T>::reserve(self.frames.len(), price, bounded)?;
        let mut score = 0i128;
        let mut calls = 0usize;
        for i in 0..self.frames.len() {
            let meta = blocks[self.frames[i].rank];
            let end = meta.offset + u64::from(meta.length);
            let candidate = T::store(score, calls, i, meta.offset)?;
            let ((best, previous), start) = frontier.choose(
                candidate,
                |j| blocks[self.frames[j].rank].offset,
                end.saturating_sub(limit),
            )?;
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

// Both grouping algorithms feed the very same checked callbacks. The
// cursor supplies only explicitly requested ranks, never overread gaps.
struct Reads<'a, L, V> {
    blocks: &'a [BlockMeta],
    buffer: Vec<u8>,
    load: L,
    visit: V,
    calls: usize,
    fetched: u64,
}

impl<L, V> Reads<'_, L, V>
where
    L: FnMut(u64, &mut [u8]) -> io::Result<()>,
    V: FnMut(usize, &[u8]) -> io::Result<()>,
{
    fn issue(
        &mut self,
        start: u64,
        end: u64,
        ranks: impl Iterator<Item = usize>,
    ) -> io::Result<()> {
        let len = (end - start) as usize;
        if len > self.buffer.len() {
            self.buffer.resize(len, 0);
        }
        (self.load)(start, &mut self.buffer[..len])?;
        self.calls += 1;
        self.fetched += len as u64;
        for rank in ranks {
            let meta = self.blocks[rank];
            let delta = (meta.offset - start) as usize;
            (self.visit)(rank, &self.buffer[delta..delta + meta.length as usize])?;
        }
        Ok(())
    }
}

/// Return false before the first callback when this batch should
/// follow the ordinary reader. The caller owns files and integrity.
pub(super) fn read(
    blocks: &[BlockMeta],
    windows: &[Range<usize>],
    policy: Option<Policy>,
    load: impl FnMut(u64, &mut [u8]) -> io::Result<()>,
    visit: impl FnMut(usize, &[u8]) -> io::Result<()>,
) -> io::Result<bool> {
    let Some(policy) = policy.filter(|_| windows.len() > 1) else {
        return Ok(false);
    };
    let Some((plan, price, slots)) = Plan::prepare(blocks, windows, READ_BYTES as u64, policy)
    else {
        return Ok(false);
    };
    let mut reads = Reads {
        blocks,
        load,
        visit,
        calls: 0,
        fetched: 0,
        buffer: Vec::with_capacity(READ_BYTES),
    };
    if slots == 0 {
        let mut ranks = windows.iter().cloned().flatten();
        for run in exact_runs(blocks, windows, READ_BYTES as u64) {
            reads.issue(run.start, run.end, ranks.by_ref().take(run.count))?;
        }
        debug_assert!(ranks.next().is_none());
    } else {
        for group in plan.groups() {
            let first = blocks[group[0].rank];
            let last = blocks[group.last().unwrap().rank];
            reads.issue(
                first.offset,
                last.offset + u64::from(last.length),
                group.iter().map(|f| f.rank),
            )?;
        }
    }
    let Reads { calls, fetched, .. } = reads;
    if policy.trace {
        if !matches!(policy.storage, Storage::Original) {
            let width = match policy.storage {
                Storage::Compact => size_of::<Compact>(),
                _ => size_of::<Candidate>(),
            };
            eprintln!(
                "fetch_frontier slots={slots} candidate_bytes={}",
                slots * width
            );
        }
        eprintln!(
            "packed_fetch multiple={} requested={} payload={} contiguous={} calls={calls} fetched={fetched} price={price}",
            policy.multiple, plan.requested, plan.payload, plan.exact_reads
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

    const MODES: [Storage; 4] = [
        Storage::Original,
        Storage::Bounded,
        Storage::Stream,
        Storage::Compact,
    ];

    fn compare_schedule(
        blocks: &[BlockMeta],
        windows: &[Range<usize>],
        limit: u64,
        multiple: u64,
        original: &Plan,
        storage: Storage,
    ) {
        let policy = Policy {
            multiple,
            storage,
            trace: false,
        };
        let (candidate, price, slots) = Plan::prepare(blocks, windows, limit, policy).unwrap();
        assert_eq!(price, original.price(multiple));
        assert_eq!(candidate.requested, original.frames.len());
        if price == 0 {
            assert_eq!((candidate.frames.capacity(), slots), (0, 0));
            let groups = exact_runs(blocks, windows, limit).map(|r| (r.start, r.end, r.count));
            let previous = original.groups().map(|g| {
                let first = blocks[g[0].rank];
                let last = blocks[g.last().unwrap().rank];
                (first.offset, last.offset + u64::from(last.length), g.len())
            });
            assert!(groups.eq(previous));
        } else {
            let step = |f: &Frame| (f.rank, f.start, f.last);
            assert!(
                candidate
                    .frames
                    .iter()
                    .map(step)
                    .eq(original.frames.iter().map(step))
            );
        }
    }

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
                        let mut plan = Plan::collect(&blocks, &windows, limit, false).unwrap();
                        let price = plan.price(factor);
                        assert_eq!(
                            plan.partition::<Candidate>(&blocks, limit, price, false),
                            Some(windows.len())
                        );
                        let mut bounded = Plan::collect(&blocks, &windows, limit, false).unwrap();
                        let expected = windows.len().min(price as usize + 2);
                        assert_eq!(
                            bounded.partition::<Candidate>(&blocks, limit, price, true),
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
                        for storage in [Storage::Stream, Storage::Compact] {
                            compare_schedule(&blocks, &windows, limit, factor, &plan, storage);
                        }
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
            let [ordinary, limited, streamed, compact] = MODES.map(|storage| {
                let policy = Some(Policy {
                    multiple,
                    storage,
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
            assert_eq!(ordinary, streamed);
            assert_eq!(ordinary, compact);
        }
    }

    #[test]
    fn bounded_planning_handles_price_ties_and_declines_overflow() {
        // Exercise a deliberately inconsistent admission directly. Even
        // when the caller promises one frame but offers two, no growth.
        let mut one = Frontier::<Candidate>::reserve(1, 0, true).unwrap();
        let first = ((0, 0), 0);
        assert_eq!(one.choose(first, |_| 0, 0), Some(first));
        assert_eq!(one.choose(((0, 1), 1), |_| 0, 0), None);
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
            let mut plan = Plan::collect(&blocks, &windows, offset, false).unwrap();
            assert_eq!(
                plan.partition::<Candidate>(&blocks, offset, u64::MAX, true),
                None
            );
            assert_eq!(
                plan.partition::<Candidate>(&blocks, offset, price, true),
                Some(blocks.len())
            );
            assert_eq!(plan.groups().count(), 1);

            // The complete span exceeds the cap by one. The first start
            // expires only *after* inserting the last tied candidate.
            let limit = offset - 25;
            let mut plan = Plan::collect(&blocks, &windows, limit, false).unwrap();
            assert_eq!(
                plan.partition::<Candidate>(&blocks, limit, price, true),
                Some(blocks.len())
            );
            assert_eq!(plan.groups().count(), 2);
        }
    }

    #[test]
    fn compact_slots_keep_file_offsets_and_global_ranks_wide() {
        assert!(Compact::store(-1, 0, 0, 0).is_none());
        assert!(Compact::store(i128::from(u32::MAX) + 1, 0, 0, 0).is_none());
        assert!(Compact::store(0, 65536, 0, 0).is_none());
        assert!(Compact::store(0, 0, 65536, 0).is_none());
        let first = 65536;
        let cap = READ_BYTES as u64;
        let count = first + MAX_FRAMES;
        let blocks = (0..count)
            .map(|i| BlockMeta {
                offset: u64::MAX - (count - i) as u64 * cap,
                length: READ_BYTES as u32,
                checksum: 0,
            })
            .collect::<Vec<_>>();
        let windows = [first..first + 1, first + 1..first + 1, first + 1..count];
        let policy = Policy {
            multiple: 4,
            storage: Storage::Compact,
            trace: false,
        };
        assert!(Plan::prepare(&blocks, &windows, cap + 1, policy).is_none());
        let (plan, price, slots) = Plan::prepare(&blocks, &windows, cap, policy).unwrap();
        assert_eq!((price, slots), (MAX_PRICE, MAX_FRAMES));
        assert_eq!(
            score(&blocks, &plan, price, cap),
            ((cap + MAX_PRICE) * MAX_FRAMES as u64, MAX_FRAMES)
        );
        assert!(
            plan.frames
                .iter()
                .zip(first..count)
                .all(|(f, rank)| f.rank == rank && f.last)
        );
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
            assert!(Plan::collect(&blocks, &requests, 256, false).is_none());
            for storage in MODES {
                let policy = Some(Policy {
                    multiple: 1,
                    trace: false,
                    storage,
                });
                assert!(
                    !read(&blocks, &requests, policy, |_, _| panic!(), |_, _| panic!()).unwrap()
                );
            }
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
        for (multiple, storage) in [1, 2, 4].into_iter().flat_map(|m| MODES.map(|s| (m, s))) {
            let policy = Some(Policy {
                multiple,
                storage,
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
