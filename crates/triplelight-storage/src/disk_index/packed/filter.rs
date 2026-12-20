//! Filter uneven tails without projecting entire target postings.
//! Buffer only 1,024 nonempty candidate words. Existing frame fences
//! locate every target block that could contain any bit in those words.
//! No extra per-frame directory or retained posting is required.
mod directory;

use super::{
    Charge, DiskIndex, Key, LISTS, Layout, MIN_ROWS, Mode as Retention, Plan, Pool, Posting, Tail,
    TermId, tracing,
};
use crate::disk_index::{BLOCK_ROWS, invalid, reader::TailFrame};
use std::{
    io,
    ops::Range,
    sync::{Arc, OnceLock, atomic::Ordering},
};

const WORDS: usize = 1024;
const MAX_FRAME: usize = BLOCK_ROWS as usize;
// Includes two nested 256 KiB coalescing buffers, both optional source
// windows, candidate and survivor masks, target ranges and frame scratch.
// Seven optional final frames add at most 7 × 256 × 16 payload bytes.
const SCRATCH: usize = 1 << 20;

#[derive(Clone, Copy)]
pub(super) enum Mode {
    Sweep,
    Fence,
    Carry,
    Target,
    Adaptive,
    Hybrid,
}

pub(super) fn configured() -> Option<Mode> {
    static ON: OnceLock<Option<Mode>> = OnceLock::new();
    *ON.get_or_init(|| match std::env::var("TL_PACKED_FILTER").as_deref() {
        Ok("sweep") => Some(Mode::Sweep),
        Ok("fence") => Some(Mode::Fence),
        Ok("carry") => Some(Mode::Carry),
        Ok("target") => Some(Mode::Target),
        Ok("adaptive") => Some(Mode::Adaptive),
        Ok("hybrid") => Some(Mode::Hybrid),
        _ => None,
    })
}

impl Pool {
    // A speculative filter should never evict useful postings. Reservations
    // share the same lock as posting admission and release on unwind.
    fn scratch(&self) -> io::Result<Option<Charge>> {
        let _guard = self.resident()?;
        if self.available.load(Ordering::Relaxed) < SCRATCH {
            return Ok(None);
        }
        self.available.fetch_sub(SCRATCH, Ordering::Relaxed);
        Ok(Some(Charge {
            available: self.available.clone(),
            bytes: SCRATCH,
        }))
    }
}

/// Only transient workspace is fungible. Never borrow a posting or
/// evict a different index's entries. Each attempt releases the pool
/// lock before trying the next index. The charge follows its origin.
fn scratch(owner: &Pool, lenders: &[Option<DiskIndex<3>>]) -> io::Result<Option<Charge>> {
    let mut held = owner.scratch()?;
    let mut source = "local";
    if held.is_none() {
        source = "declined";
        for index in lenders.iter().flatten() {
            if let Some(charge) = index.lend_scratch(owner)? {
                source = "borrowed";
                held = Some(charge);
                break;
            }
        }
    }
    if tracing() {
        eprintln!("packed_scratch source={source} requested={SCRATCH}");
    }
    Ok(held)
}

// The selection algorithm only needs sorted candidate masks and the
// existing last-key directory. DiskIndex owns I/O and all verification.
struct Batch {
    candidates: Vec<(u64, u64)>,
    at: usize,
    more: bool,
}

impl Batch {
    fn new() -> Self {
        Self {
            candidates: Vec::with_capacity(WORDS),
            at: 0,
            more: false,
        }
    }

    fn push(&mut self, word: u64, mask: u64) -> io::Result<()> {
        if mask == 0 {
            return Err(invalid("empty candidate mask"));
        }
        if let Some((last, bits)) = self.candidates.last_mut()
            && *last == word
        {
            *bits |= mask;
        } else {
            if self.candidates.len() == WORDS {
                return Err(invalid("excess candidate words"));
            }
            self.candidates.push((word, mask))
        }
        Ok(())
    }

    fn overlap(&mut self, word: u64, bits: u64) -> Option<u64> {
        while self.candidates.get(self.at).is_some_and(|c| c.0 < word) {
            self.at += 1;
        }
        if let Some(&(x, mask)) = self.candidates.get(self.at)
            && x == word
        {
            // Keep the word across callbacks and frames. Each target
            // ID occurs at most once, even across physical boundaries.
            return Some(mask & bits);
        }
        None
    }

    fn full(&self) -> bool {
        self.candidates.len() > WORDS - MAX_FRAME
    }

    fn clear(&mut self) {
        self.candidates.clear();
        self.at = 0;
        self.more = false;
    }
}

fn consume(word: u64, mut live: u64, emit: &mut Option<&mut dyn FnMut(TermId)>) -> u64 {
    let count = u64::from(live.count_ones());
    if let Some(out) = emit {
        while live != 0 {
            out(TermId((word << 6) | u64::from(live.trailing_zeros())));
            live &= live - 1;
        }
    }
    count
}

// A target posting earns its build cost when the small list can touch
// a large fraction of its frames. A concentrated input benefits from
// existing fences instead. The bounds below affect plan choice only.
fn adaptive(n: u64, frames: u64, span: u64, retain: bool) -> Option<Mode> {
    if retain && span.saturating_mul(2) >= frames && n.saturating_mul(4) >= frames {
        Some(Mode::Target)
    } else if n >= span.saturating_mul(4) {
        Some(Mode::Fence)
    } else {
        None
    }
}

#[derive(Clone, Copy)]
pub(super) enum Multi {
    Window,
    Feedback,
    Carry,
    Adaptive,
}

pub(super) fn configured_multi() -> Option<Multi> {
    static ON: OnceLock<Option<Multi>> = OnceLock::new();
    *ON.get_or_init(|| match std::env::var("TL_PACKED_MULTI").as_deref() {
        Ok("window") => Some(Multi::Window),
        Ok("feedback") => Some(Multi::Feedback),
        Ok("carry") => Some(Multi::Carry),
        Ok("adaptive") => Some(Multi::Adaptive),
        _ => None,
    })
}

impl Batch {
    fn cardinality(&self) -> u64 {
        self.candidates
            .iter()
            .map(|(_, bits)| u64::from(bits.count_ones()))
            .sum()
    }

    fn restrict(&mut self, live: &[u64]) {
        let mut keep = live.iter();
        self.candidates.retain_mut(|(_, mask)| {
            *mask = *keep.next().unwrap();
            *mask != 0
        });
        self.at = 0;
    }

    fn resident(&mut self, tail: &Tail, check: &dyn Fn()) {
        match tail {
            Tail::Dense(words) => self.candidates.retain_mut(|(word, mask)| {
                *mask &= words.mask(*word);
                *mask != 0
            }),
            Tail::Sparse(runs) => {
                let mut seek = runs.monotone();
                let mut polls = 0usize;
                self.candidates.retain_mut(|(word, mask)| {
                    if polls.is_multiple_of(64) {
                        check()
                    }
                    polls += 1;
                    let mut bits = *mask;
                    *mask = 0;
                    while bits != 0 {
                        let low = TermId((*word << 6) | u64::from(bits.trailing_zeros()));
                        let Some(TermId(found)) = seek(low) else {
                            break;
                        };
                        if found >> 6 != *word {
                            break;
                        }
                        let bit = 1u64 << (found & 63);
                        *mask |= bits & bit;
                        // No key between the requested low bit and the
                        // returned lower bound can occur in this run.
                        bits &= !(bit | (bit - 1));
                    }
                    *mask != 0
                });
            }
        }
    }

    fn finish(&self, emit: &mut Option<&mut dyn FnMut(TermId)>) -> u64 {
        let mut total = 0;
        for &(word, bits) in &self.candidates {
            total += consume(word, bits, emit);
        }
        total
    }
}

/// A view of one exact two-key interval. Its directory slice is
/// restricted to blocks belonging to this prefix. Fence arithmetic
/// below needs neither file access nor the rest of the permutation.
struct Prefix<'a> {
    key: Key,
    rows: Range<u64>,
    pool: &'a Pool,
    fences: &'a [[TermId; 3]],
}

impl DiskIndex<3> {
    fn lend_scratch(&self, owner: &Pool) -> io::Result<Option<Charge>> {
        match self.packed.as_deref() {
            Some(pool) if !std::ptr::eq(pool, owner) => pool.scratch(),
            _ => Ok(None),
        }
    }

    fn prefix_window(&self, key: Key) -> io::Result<Option<Prefix<'_>>> {
        let Some(pool) = &self.packed else {
            return Ok(None);
        };
        let rows = self.range(&key)?;
        let blocks = (rows.start / BLOCK_ROWS) as usize..rows.end.div_ceil(BLOCK_ROWS) as usize;
        Ok(Some(Prefix {
            key,
            rows,
            pool,
            fences: &self.last_keys[blocks],
        }))
    }
}

impl Prefix<'_> {
    fn first(&self) -> usize {
        (self.rows.start / BLOCK_ROWS) as usize
    }
    fn len(&self) -> u64 {
        self.rows.end - self.rows.start
    }

    fn span(&self, low: TermId, high: TermId) -> usize {
        let [a, b] = self.key;
        let locate = |id| self.fences.partition_point(|&k| k < [a, b, id]);
        (locate(high) + 1)
            .min(self.fences.len())
            .saturating_sub(locate(low))
    }
    /// If x might be present, its only possible block is the first with
    /// fence >= [prefix,x]. This map is monotone. Thus the images of a
    /// word's lowest and highest set bits enclose every possible hit,
    /// even when one 64-ID word straddles two physical frames.
    fn windows(
        &self,
        cursor: &mut directory::Cursor,
        candidates: &[(u64, u64)],
        mode: Mode,
        out: &mut Vec<Range<usize>>,
    ) {
        let [a, b] = self.key;
        cursor.start_batch();
        let origin = self.first();
        out.clear();
        for &(word, mask) in candidates {
            let low = [a, b, TermId((word << 6) | u64::from(mask.trailing_zeros()))];
            let high = [
                a,
                b,
                TermId((word << 6) | u64::from(63 - mask.leading_zeros())),
            ];
            let Some(blocks) = cursor.window(self.fences, low, high) else {
                break;
            };
            let first = origin + blocks.start;
            let end = origin + blocks.end;
            if let Some(last) = out.last_mut()
                && (matches!(mode, Mode::Sweep) || first <= last.end)
            {
                last.end = end;
            } else {
                out.push(first..end)
            }
        }
    }
}

/// A later source batch can revisit only the last target frame reached
/// by its predecessor. The saved masks cover the whole checked frame,
/// including IDs higher than the previous batch's highest live bit.
#[derive(Default)]
struct Boundary {
    page: Option<usize>,
    masks: Vec<(u64, u64)>,
    replays: u64,
}

impl Boundary {
    fn replay(&mut self, windows: &mut [Range<usize>], mut add: impl FnMut(u64, u64)) {
        if let Some(first) = windows.first_mut()
            && Some(first.start) == self.page
        {
            for &(word, bits) in &self.masks {
                add(word, bits);
            }
            first.start += 1;
            self.replays += 1;
        }
    }

    fn capture(
        &mut self,
        page: usize,
        frame: TailFrame<'_>,
        mut add: impl FnMut(u64, u64),
    ) -> io::Result<()> {
        self.page = None;
        self.masks.clear();
        self.masks.reserve_exact(MAX_FRAME);
        frame.words(|word, bits| {
            if self.masks.len() == MAX_FRAME {
                return Err(invalid("excess boundary masks"));
            }
            self.masks.push((word, bits));
            add(word, bits);
            Ok(())
        })?;
        self.page = Some(page);
        Ok(())
    }
}

struct Interval<'a> {
    index: &'a DiskIndex<3>,
    prefix: Prefix<'a>,
    cached: Option<Arc<Posting>>,
    boundary: Option<Boundary>,
    cursor: directory::Cursor,
    eliminated: u64,
    visits: u64,
    direct: usize,
    rank: usize,
}

impl<'a> Interval<'a> {
    fn open(index: &'a DiskIndex<3>, key: Key, rank: usize) -> io::Result<Option<Self>> {
        let Some(prefix) = index.prefix_window(key)? else {
            return Ok(None);
        };
        Ok(Some(Self {
            index,
            prefix,
            rank,
            cached: None,
            boundary: None,
            cursor: directory::Cursor::new(tracing()),
            eliminated: 0,
            visits: 0,
            direct: 0,
        }))
    }

    /// Every frame contributes at most 256 words. Flush only between
    /// checked source frames. A split word has disjoint bits in each.
    fn drive(
        &self,
        check: &dyn Fn(),
        mut flush: impl FnMut(&mut Batch) -> io::Result<()>,
    ) -> io::Result<usize> {
        let mut batch = Batch::new();
        let mut remaining = self.prefix.fences.len();
        let frames = self.index.fold_tail(
            self.prefix.key,
            self.prefix.rows.clone(),
            self.prefix.pool.mode != Retention::Decoded,
            check,
            |frame| {
                frame.words(|word, bits| batch.push(word, bits))?;
                remaining -= 1;
                if batch.full() {
                    batch.more = remaining != 0;
                    flush(&mut batch)?;
                    batch.clear();
                }
                Ok(())
            },
        )?;
        if !batch.candidates.is_empty() {
            flush(&mut batch)?;
        }
        Ok(frames)
    }

    fn replays(&self) -> u64 {
        self.boundary.as_ref().map_or(0, |b| b.replays)
    }

    /// Score the same logical requests as feedback without carry. A
    /// replay avoids a read and leaves the next batch order unchanged.
    fn efficiency(&self, other: &Self) -> std::cmp::Ordering {
        let left =
            (1 + u128::from(self.eliminated)) * (1 + u128::from(other.visits + other.replays()));
        let right =
            (1 + u128::from(other.eliminated)) * (1 + u128::from(self.visits + self.replays()));
        right.cmp(&left)
    }

    /// A target word can straddle two checked frames. Supply each
    /// nonempty fragment to either final consumption or the next stage.
    fn read(
        &mut self,
        batch: &mut Batch,
        mode: Mode,
        windows: &mut Vec<Range<usize>>,
        check: &dyn Fn(),
        mut accept: impl FnMut(usize, u64, u64),
    ) -> io::Result<()> {
        self.prefix
            .windows(&mut self.cursor, &batch.candidates, mode, windows);
        let more = batch.more;
        let mut push = |word, bits| {
            if let Some(mask) = batch.overlap(word, bits) {
                accept(batch.at, word, mask);
            }
        };
        if let Some(boundary) = &mut self.boundary {
            boundary.replay(windows, &mut push);
        }
        let last = windows.last().map_or(0, |run| run.end);
        for run in windows.drain(..).filter(|run| !run.is_empty()) {
            let start = (run.start as u64 * BLOCK_ROWS).max(self.prefix.rows.start);
            let end = (run.end as u64 * BLOCK_ROWS).min(self.prefix.rows.end);
            self.visits += run.len() as u64;
            let mut next = run.start;
            let frames = self.index.fold_tail(
                self.prefix.key,
                start..end,
                self.prefix.pool.mode != Retention::Decoded,
                check,
                |frame| {
                    next += 1;
                    if more
                        && next == last
                        && let Some(boundary) = &mut self.boundary
                    {
                        return boundary.capture(last - 1, frame, &mut push);
                    }
                    frame.words(|word, bits| {
                        push(word, bits);
                        Ok(())
                    })
                },
            )?;
            self.direct += frames;
        }
        Ok(())
    }

    fn restrict(
        &mut self,
        batch: &mut Batch,
        windows: &mut Vec<Range<usize>>,
        live: &mut Vec<u64>,
        check: &dyn Fn(),
    ) -> io::Result<()> {
        if let Some(hit) = &self.cached {
            batch.resident(&hit.tail, check);
            return Ok(());
        }
        live.clear();
        live.resize(batch.candidates.len(), 0);
        self.read(batch, Mode::Fence, windows, check, |at, _, bits| {
            live[at] |= bits
        })?;
        batch.restrict(live);
        Ok(())
    }
}

/// Only survivors reach a later target. Rank by cardinality initially
/// and optionally learn from completed batches of this request only.
pub(super) fn many(
    lenders: &[Option<DiskIndex<3>>],
    mode: Multi,
    inputs: &[(&DiskIndex<3>, Key)],
    check: &dyn Fn(),
    emit: &mut Option<&mut dyn FnMut(TermId)>,
) -> io::Result<Option<u64>> {
    if !(3..=LISTS).contains(&inputs.len()) {
        return Ok(None);
    }
    let mut sides = Vec::with_capacity(inputs.len());
    for (rank, &(index, key)) in inputs.iter().enumerate() {
        check();
        let Some(side) = Interval::open(index, key, rank)? else {
            return Ok(None);
        };
        sides.push(side);
    }
    sides.sort_by_key(|s| s.prefix.len());
    let (source, rest) = sides.split_first_mut().unwrap();
    let n = source.prefix.len();
    let m = rest.last().unwrap().prefix.len();
    if n < 32 || m < MIN_ROWS || (n >= MIN_ROWS && m <= n.saturating_mul(16)) {
        return Ok(None);
    }
    let Some(_guard) = scratch(source.prefix.pool, lenders)? else {
        return Ok(None);
    };
    for side in &mut *rest {
        if matches!(mode, Multi::Adaptive) {
            side.cached = side.prefix.pool.lookup(side.prefix.key)?;
        } else if matches!(mode, Multi::Carry) {
            side.boundary = Some(Boundary::default());
        }
    }
    let mut windows = Vec::with_capacity(WORDS);
    let mut live = Vec::with_capacity(WORDS);
    let mut rounds = 0;
    let mut changes = 0;
    let mut count = 0;
    let source_direct = source.drive(check, |batch| {
        let mut left = batch.cardinality();
        if left == 0 {
            return Ok(());
        }
        if rounds != 0 && !matches!(mode, Multi::Window) {
            let before = rest[0].rank;
            rest.sort_by(Interval::efficiency);
            changes += usize::from(before != rest[0].rank);
        }
        rounds += 1;
        for side in &mut *rest {
            check();
            side.restrict(batch, &mut windows, &mut live, check)?;
            let survivors = batch.cardinality();
            side.eliminated += left - survivors;
            if survivors == 0 {
                break;
            }
            left = survivors;
        }
        count += batch.finish(emit);
        Ok(())
    })?;
    if tracing() {
        directory::report(rest.iter().map(|side| &side.cursor));
        let policy = match mode {
            Multi::Window => "window",
            Multi::Feedback => "feedback",
            Multi::Carry => {
                let replays = rest.iter().map(Interval::replays).sum::<u64>();
                eprintln!("packed_carry replays={replays}");
                "carry"
            }
            Multi::Adaptive => "adaptive",
        };
        let resident = rest.iter().filter(|s| s.cached.is_some()).count();
        let visits = rest.iter().map(|s| s.visits).sum::<u64>();
        let blocks = rest.iter().map(|s| s.prefix.fences.len()).sum::<usize>();
        let direct = source_direct + rest.iter().map(|s| s.direct).sum::<usize>();
        eprintln!(
            "packed_multi policy={policy} input_rows={n} rounds={rounds} changes={changes} resident={resident} target_blocks={blocks} visits={visits} direct_frames={direct}"
        );
    }
    Ok(Some(count))
}

pub(super) fn pair(
    lenders: &[Option<DiskIndex<3>>],
    mode: Mode,
    [(a, ka), (b, kb)]: [(&DiskIndex<3>, Key); 2],
    check: &dyn Fn(),
    emit: &mut Option<&mut dyn FnMut(TermId)>,
) -> io::Result<Option<u64>> {
    check();
    let (Some(a), Some(b)) = (Interval::open(a, ka, 0)?, Interval::open(b, kb, 1)?) else {
        return Ok(None);
    };
    let (scan, mut probe) = if a.prefix.len() <= b.prefix.len() {
        (a, b)
    } else {
        (b, a)
    };
    let n = scan.prefix.len();
    let m = probe.prefix.len();
    let (source, left, small, ps) = (
        scan.index,
        scan.prefix.key,
        scan.prefix.rows.clone(),
        scan.prefix.pool,
    );
    let (target, right, pt) = (probe.index, probe.prefix.key, probe.prefix.pool);
    if n < 32 || m < MIN_ROWS || (n >= MIN_ROWS && m <= n.saturating_mul(16)) {
        return Ok(None);
    }
    let blocks = probe.prefix.fences.len();
    let resident = pt.lookup(right)?;
    let mut fallback = false;
    let route = match (mode, resident.as_deref()) {
        (Mode::Hybrid | Mode::Adaptive | Mode::Target, Some(hit))
            if matches!(&hit.tail, Tail::Dense(_)) =>
        {
            Mode::Target
        }
        (_, Some(_)) => return Ok(None),
        (Mode::Hybrid | Mode::Adaptive, None) => {
            let span = probe
                .prefix
                .span(source.get(small.start)?[2], source.get(small.end - 1)?[2]);
            // A broad request can justify a bitmap even when the
            // source is too thin for independent frame reads. Retry
            // the fence plan only if it passes its own density test.
            fallback = matches!(mode, Mode::Hybrid) && n >= (span as u64).saturating_mul(4);
            let retain = matches!(pt.mode, Retention::Full | Retention::Reuse);
            let Some(chosen) = adaptive(n, blocks as u64, span as u64, retain) else {
                return Ok(None);
            };
            chosen
        }
        (other, None) => other,
    };
    let route = if matches!(route, Mode::Target) {
        // Project only the larger side. Feed the source frame by
        // frame into its mask, even when it has fewer than 512 rows.
        let plan = match resident {
            Some(hit) => Some(Plan::Reuse(hit)),
            None => target.plan(right, check)?,
        };
        // Missing or rejected plans have emitted nothing. Returning
        // an error, in contrast, always aborts the entire operation.
        if let Some(plan) = plan.filter(|p| {
            !matches!(
                p,
                Plan::Scan {
                    layout: Layout::Sparse(_),
                    ..
                }
            )
        }) {
            let visits = if matches!(plan, Plan::Reuse(_)) {
                0
            } else {
                blocks
            };
            if let Some(posting) = target.project(plan, check)?
                && let Tail::Dense(words) = &posting.tail
            {
                let mut count = 0;
                let frames = source.fold_tail(
                    left,
                    small,
                    ps.mode != Retention::Decoded,
                    check,
                    |frame| {
                        frame.words(|word, bits| {
                            count += consume(word, bits & words.mask(word), emit);
                            Ok(())
                        })
                    },
                )?;
                if tracing() {
                    let direct = frames;
                    eprintln!(
                        "packed_filter mode=target input_rows={n} target_blocks={} visits={visits} direct_frames={direct}",
                        blocks
                    );
                }
                return Ok(Some(count));
            }
        }
        if !fallback {
            return Ok(None);
        }
        Mode::Fence
    } else {
        route
    };
    let Some(_scratch) = scratch(pt, lenders)? else {
        return Ok(None);
    };
    if matches!(route, Mode::Carry) {
        probe.boundary = Some(Boundary::default());
    }
    let mut windows = Vec::with_capacity(WORDS);
    let mut count = 0;
    let source_direct = scan.drive(check, |batch| {
        probe.read(batch, route, &mut windows, check, |_, word, mask| {
            count += consume(word, mask, emit);
        })
    })?;
    if tracing() {
        directory::report(std::iter::once(&probe.cursor));
        let kind = match route {
            Mode::Sweep => "sweep",
            Mode::Carry => {
                eprintln!("packed_carry replays={}", probe.replays());
                "carry"
            }
            _ => "fence",
        };
        let direct = source_direct + probe.direct;
        let visited = probe.visits;
        eprintln!(
            "packed_filter mode={kind} input_rows={n} target_blocks={} visits={visited} direct_frames={direct}",
            blocks
        );
    }
    Ok(Some(count))
}

#[cfg(test)]
mod tests {
    use super::super::Shape;
    use super::*;

    #[test]
    fn carry_replays_only_the_previous_rank_and_discards_a_failed_replacement() {
        let rows: Vec<_> = (1..=BLOCK_ROWS)
            .map(|n| [TermId(1), TermId(3), TermId(n)])
            .collect();
        let bytes = crate::block_codec::encode(&rows, false).unwrap();
        let valid = TailFrame::Packed {
            bytes: &bytes,
            prev: None,
            last: rows[MAX_FRAME - 1],
        };
        let mut boundary = Boundary::default();
        let mut actual = vec![];
        boundary
            .capture(7, valid, |word, bits| actual.push((word, bits)))
            .unwrap();
        assert_eq!(
            actual
                .iter()
                .map(|(_, bits)| bits.count_ones())
                .sum::<u32>(),
            MAX_FRAME as u32
        );
        let mut runs = vec![7..9, 11..15];
        let mut replayed = vec![];
        boundary.replay(&mut runs, |word, bits| replayed.push((word, bits)));
        assert_eq!(actual, replayed);
        assert_eq!(runs, [8..9, 11..15]);
        boundary.replay(&mut runs, |_, _| panic!("wrong target rank"));
        assert_eq!(boundary.replays, 1);

        let invalid = TailFrame::Packed {
            bytes: &bytes,
            prev: None,
            last: rows[MAX_FRAME - 2],
        };
        assert!(boundary.capture(8, invalid, |_, _| {}).is_err());
        assert!(boundary.page.is_none());
        boundary.replay(&mut runs, |_, _| panic!("partial frame reused"));
        assert_eq!(boundary.replays, 1);
    }

    #[test]
    fn frame_budget_holds_at_every_prefix_alignment_and_both_id_extremes() {
        let pool = Pool::new(Retention::Stream, Shape::Adaptive, 1 << 20);
        for origin in [1, u64::MAX - 4095] {
            let target: Vec<u64> = (0..1001).map(|i| origin + i * 3).collect();
            let source: Vec<u64> = (0..820).map(|i| origin + i * 5).collect();
            for skip in 0..MAX_FRAME {
                let start = 2 * MAX_FRAME + skip;
                for suffix in [0, 1] {
                    // Include the first following prefix when the last frame
                    // is not full. Its fence outranks every target ID.
                    let pad =
                        usize::from(!(skip + target.len()).is_multiple_of(MAX_FRAME)) * suffix;
                    let mut physical = vec![[TermId(1); 3]; skip];
                    physical.extend(target.iter().map(|&x| [TermId(2), TermId(3), TermId(x)]));
                    if pad == 1 {
                        physical.push([TermId(3); 3]);
                    }
                    let fences: Vec<_> = physical
                        .chunks(MAX_FRAME)
                        .map(|rows| *rows.last().unwrap())
                        .collect();
                    let prefix = Prefix {
                        key: [TermId(2), TermId(3)],
                        pool: &pool,
                        rows: start as u64..(start + target.len()) as u64,
                        fences: &fences,
                    };
                    let mut batch = Batch::new();
                    let mut runs = vec![];
                    let mut fence = directory::Cursor::new(false);
                    let mut sweep_cursor = directory::Cursor::new(false);
                    let mut visits = 0;
                    let mut sweep = 0;
                    let mut words = 0;
                    // Split words across adjacent batches. Drop every third
                    // batch to model an earlier target eliminating it.
                    let mut rounds = 0;
                    for (round, ids) in source.chunks(19).enumerate() {
                        if round % 3 == 1 {
                            continue;
                        }
                        rounds += 1;
                        batch.clear();
                        for &x in ids {
                            batch.push(x >> 6, 1 << (x & 63)).unwrap();
                        }
                        words += batch.candidates.len();
                        prefix.windows(&mut fence, &batch.candidates, Mode::Fence, &mut runs);
                        assert!(runs.windows(2).all(|rs| rs[0].end < rs[1].start));
                        visits += runs.iter().map(Range::len).sum::<usize>();
                        for &x in ids {
                            if let Ok(at) = target.binary_search(&x) {
                                let block = (start + at) / MAX_FRAME;
                                assert!(runs.iter().any(|run| run.contains(&block)));
                            }
                        }
                        prefix.windows(
                            &mut sweep_cursor,
                            &batch.candidates,
                            Mode::Sweep,
                            &mut runs,
                        );
                        sweep += runs.iter().map(Range::len).sum::<usize>();
                    }
                    let cap = fences.len() + rounds - 1;
                    assert!(visits <= cap.min(2 * words));
                    assert!(sweep <= cap);
                }
            }
        }
    }
}
