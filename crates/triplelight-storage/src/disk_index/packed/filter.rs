//! Filter an uneven pair without projecting the whole larger tail.
//! Buffer only 1,024 nonempty candidate words. Existing frame fences
//! locate every target block that could contain any bit in those words.
//! No extra per-frame directory or retained posting is required.
use super::{
    Charge, DiskIndex, Key, Layout, MIN_ROWS, Mode as Retention, Plan, Pool, Tail, TermId, tracing,
};
use crate::disk_index::{BLOCK_ROWS, invalid};
use std::{
    io,
    ops::Range,
    sync::{OnceLock, atomic::Ordering},
};

const WORDS: usize = 1024;
const MAX_FRAME: usize = BLOCK_ROWS as usize;
// Includes two nested 256 KiB coalescing buffers, both optional source
// windows, candidate masks and target ranges, plus frame scratch.
const SCRATCH: usize = 1 << 20;

#[derive(Clone, Copy)]
pub(super) enum Mode {
    Sweep,
    Fence,
    Target,
    Adaptive,
    Hybrid,
}

pub(super) fn configured() -> Option<Mode> {
    static ON: OnceLock<Option<Mode>> = OnceLock::new();
    *ON.get_or_init(|| match std::env::var("TL_PACKED_FILTER").as_deref() {
        Ok("sweep") => Some(Mode::Sweep),
        Ok("fence") => Some(Mode::Fence),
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

// The selection algorithm only needs sorted candidate masks and the
// existing last-key directory. DiskIndex owns I/O and all verification.
struct Batch {
    candidates: Vec<(u64, u64)>,
    at: usize,
    count: u64,
}

impl Batch {
    fn new() -> Self {
        Self {
            candidates: Vec::with_capacity(WORDS),
            at: 0,
            count: 0,
        }
    }

    /// If x might be present, its only possible block is the first with
    /// fence >= [prefix,x]. This map is monotone. Thus the images of a
    /// word's lowest and highest set bits enclose every possible hit,
    /// even when one 64-ID word straddles two physical frames.
    fn windows(
        &self,
        [a, b]: Key,
        mut blocks: Range<usize>,
        fence: &[[TermId; 3]],
        mode: Mode,
        out: &mut Vec<Range<usize>>,
    ) {
        out.clear();
        for &(word, mask) in &self.candidates {
            let low = [a, b, TermId((word << 6) | u64::from(mask.trailing_zeros()))];
            let high = [
                a,
                b,
                TermId((word << 6) | u64::from(63 - mask.leading_zeros())),
            ];
            if blocks.start == blocks.end {
                break;
            }
            if fence[blocks.start] < low {
                blocks.start += fence[blocks.clone()].partition_point(|&k| k < low);
            }
            if blocks.start == blocks.end {
                break;
            }
            let first = blocks.start;
            while blocks.start + 1 < blocks.end && fence[blocks.start] < high {
                blocks.start += 1;
            }
            let end = blocks.start + 1;
            if let Some(last) = out.last_mut()
                && (matches!(mode, Mode::Sweep) || first <= last.end)
            {
                last.end = end;
            } else {
                out.push(first..end)
            }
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

    fn match_word(&mut self, word: u64, bits: u64, emit: &mut Option<&mut dyn FnMut(TermId)>) {
        while self.candidates.get(self.at).is_some_and(|c| c.0 < word) {
            self.at += 1;
        }
        if let Some(&(x, mask)) = self.candidates.get(self.at)
            && x == word
        {
            // Keep the word across callbacks and frames. Each target
            // ID occurs at most once, even across physical boundaries.
            self.count += consume(word, mask & bits, emit);
        }
    }

    fn full(&self) -> bool {
        self.candidates.len() > WORDS - MAX_FRAME
    }

    fn clear(&mut self) {
        self.candidates.clear();
        self.at = 0;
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

impl DiskIndex<3> {
    pub(super) fn filter_pair(
        mode: Mode,
        [(a, ka), (b, kb)]: [(&Self, Key); 2],
        check: &dyn Fn(),
        emit: &mut Option<&mut dyn FnMut(TermId)>,
    ) -> io::Result<Option<u64>> {
        let (Some(pa), Some(pb)) = (&a.packed, &b.packed) else {
            return Ok(None);
        };
        check();
        let mut sides = [(a, ka, a.range(&ka)?, pa), (b, kb, b.range(&kb)?, pb)];
        sides.sort_unstable_by_key(|(_, _, rows, _)| rows.end - rows.start);
        let [(source, left, small, ps), (target, right, big, pt)] = sides;
        let n = small.end - small.start;
        let m = big.end - big.start;
        if n < 32 || m < MIN_ROWS || (n >= MIN_ROWS && m <= n.saturating_mul(16)) {
            return Ok(None);
        }
        let blocks = (big.start / BLOCK_ROWS) as usize..big.end.div_ceil(BLOCK_ROWS) as usize;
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
                let fences = &target.last_keys[blocks.clone()];
                let locate = |id| fences.partition_point(|&k| k < [right[0], right[1], id]);
                let lo = locate(source.get(small.start)?[2]);
                let hi = locate(source.get(small.end - 1)?[2]);
                let span = (hi + 1).min(fences.len()).saturating_sub(lo);
                // A broad request can justify a bitmap even when the
                // source is too thin for independent frame reads. Retry
                // the fence plan only if it passes its own density test.
                fallback = matches!(mode, Mode::Hybrid) && n >= (span as u64).saturating_mul(4);
                let retain = matches!(pt.mode, Retention::Full | Retention::Reuse);
                let Some(chosen) = adaptive(n, blocks.len() as u64, span as u64, retain) else {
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
                    blocks.len()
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
                            blocks.len()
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
        let Some(_scratch) = pt.scratch()? else {
            return Ok(None);
        };
        let mut windows = Vec::with_capacity(WORDS);
        let mut visited = 0;
        let mut direct = 0;
        let mut flush = |batch: &mut Batch| -> io::Result<()> {
            batch.windows(
                right,
                blocks.clone(),
                &target.last_keys,
                route,
                &mut windows,
            );
            for run in windows.drain(..) {
                let start = (run.start as u64 * BLOCK_ROWS).max(big.start);
                let end = (run.end as u64 * BLOCK_ROWS).min(big.end);
                visited += run.len();
                let frames = target.fold_tail(
                    right,
                    start..end,
                    pt.mode != Retention::Decoded,
                    check,
                    |frame| {
                        frame.words(|word, bits| {
                            batch.match_word(word, bits, emit);
                            Ok(())
                        })
                    },
                )?;
                direct += frames;
            }
            batch.clear();
            Ok(())
        };
        let mut batch = Batch::new();
        let frames =
            source.fold_tail(left, small, ps.mode != Retention::Decoded, check, |frame| {
                frame.words(|x, m| batch.push(x, m))?;
                // Every frame contributes at most 256 words. Flush only
                // between fully checked frames. Split words have disjoint
                // bits on each side, so rereading a block cannot duplicate hits.
                if batch.full() {
                    flush(&mut batch)?;
                }
                Ok(())
            })?;
        flush(&mut batch)?;
        if tracing() {
            let kind = if matches!(route, Mode::Sweep) {
                "sweep"
            } else {
                "fence"
            };
            direct += frames;
            eprintln!(
                "packed_filter mode={kind} input_rows={n} target_blocks={} visits={visited} direct_frames={direct}",
                blocks.len()
            );
        }
        Ok(Some(batch.count))
    }
}
