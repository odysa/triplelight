//! Raw block reads below the index cache and cursors. Individual misses and
//! uncached verification runs share all decoding and integrity checks.

mod access;
mod certified;
mod donor;
#[cfg(test)]
mod edges;
mod fetch;
mod ranks;
mod subjects;

// The packed pool owns the allocation and its lifetime. Only this
// reader can establish a proof from validated physical frames.
pub(super) use certified::Marks;
use super::{
    BLOCK_ROWS, DiskIndex, READ_INDEX, SupportedWidth, Width, decode_row, invalid,
    read_exact_at_traced, row_bytes, timed_read,
};
use crate::{block_codec, model::TermId};
use sha2::{Digest, Sha256};
use std::{io, ops::Range, sync::{Arc, atomic::Ordering}};

pub(super) const READ_BYTES: usize = 256 << 10;
pub(super) const TRIPLE_FRAME_BYTES: usize = 27 + 24 * BLOCK_ROWS as usize;

thread_local! {
    /// Per-thread scratch buffer for raw on-disk block bytes, avoiding a heap allocation on every cache miss.
    static READ_BUF: std::cell::RefCell<Vec<u8>> = const { std::cell::RefCell::new(Vec::new()) };
}

impl<const N: usize> DiskIndex<N>
where
    Width<N>: SupportedWidth<N>,
{
    /// Reads, checksums, decodes and validates one block from the file (no caching).
    pub(super) fn read_block(&self, id: u64) -> io::Result<Vec<[TermId; N]>> {
        let mut rows = Vec::new();
        self.read_block_into(id, &mut rows)?;
        Ok(rows)
    }
    /// Reads, checksums, decodes and validates one block directly into `out`, reusing its allocation (no caching).
    pub(crate) fn read_block_into(&self, id: u64, out: &mut Vec<[TermId; N]>) -> io::Result<()> {
        timed_read(READ_INDEX, || self.read_block_into_untimed(id, out))
    }
    fn read_block_into_untimed(&self, id: u64, out: &mut Vec<[TermId; N]>) -> io::Result<()> {
        let start = id
            .checked_mul(BLOCK_ROWS)
            .ok_or_else(|| invalid("block overflow"))?;
        if start >= self.rows {
            out.clear();
            return Err(invalid("block out of range"));
        }
        let n = (self.rows - start).min(BLOCK_ROWS) as usize;
        let idx = id as usize;
        let meta = self.blocks.get(idx).ok_or_else(|| {
            out.clear();
            invalid("missing block directory entry")
        })?;
        READ_BUF
            .with(|buf| {
                let mut buf = buf.borrow_mut();
                let block_len = meta.length as usize;
                if buf.len() < block_len {
                    buf.resize(block_len, 0);
                }
                let bytes = &mut buf[..block_len];
                read_exact_at_traced(&self.file, bytes, meta.offset, self.trace_slot)?;
                self.decode_checked(idx, n, bytes, out)
            })
            .inspect_err(|_| out.clear())
    }
    fn verify_bytes(&self, idx: usize, bytes: &[u8]) -> io::Result<()> {
        let checksum_ok = match &self.legacy_sha256 {
            None => block_codec::crc32c(bytes) == self.blocks[idx].checksum,
            Some(hashes) => Sha256::digest(bytes).as_slice() == hashes[idx],
        };
        if !checksum_ok {
            return Err(invalid("index block checksum mismatch"));
        }
        Ok(())
    }
    /// A single integrity check for both individual and coalesced block reads.
    fn decode_checked(
        &self,
        idx: usize,
        n: usize,
        bytes: &[u8],
        out: &mut Vec<[TermId; N]>,
    ) -> io::Result<()> {
        self.verify_bytes(idx, bytes)?;
        if let Some(codec) = self.codec {
            if let Some(source) = &self.osp
                && bytes.len() == super::shared::REFERENCE
            {
                super::shared::project(source, bytes, n, codec, out)?;
            } else {
                codec.decode_into(bytes, n, out)?;
            }
        } else {
            out.clear();
            out.reserve(n);
            out.extend(
                bytes
                    .chunks_exact(row_bytes(N) as usize)
                    .map(decode_row::<N>),
            );
        }
        if out.last() != Some(&self.last_keys[idx])
            || (idx > 0 && out[0] <= self.last_keys[idx - 1])
        {
            out.clear();
            return Err(invalid("invalid index block ordering"));
        }
        if !self.validation.folded(out) {
            let mut prev: Option<[TermId; N]> = None;
            for &row in out.iter() {
                if row.iter().any(|id| id.0 == 0) || prev.is_some_and(|p| p >= row) {
                    out.clear();
                    return Err(invalid("invalid index block ordering"));
                }
                prev = Some(row);
            }
            self.validation.check_domain(out)?;
        }
        if let Some(offsets) = &self.run_offsets {
            offsets.verify(idx, &self.last_keys, out, self.validation)?;
        }
        Ok(())
    }
    /// Re-read and validate a range of whole blocks without consulting or
    /// populating the query cache, reusing the decoded block allocation.
    pub(crate) fn visit_uncached(
        &self,
        blocks: std::ops::Range<usize>,
        mut visit: impl FnMut(&[[TermId; N]]) -> io::Result<()>,
    ) -> io::Result<()> {
        let mut rows = Vec::new();
        self.visit_frames(blocks, READ_BYTES, |i, n, bytes, _| {
            timed_read(READ_INDEX, || self.decode_checked(i, n, bytes, &mut rows))?;
            visit(&rows)
        })
    }

    fn visit_frames(
        &self,
        blocks: std::ops::Range<usize>,
        read_limit: usize,
        mut visit: impl FnMut(usize, usize, &[u8], &[u8]) -> io::Result<()>,
    ) -> io::Result<()> {
        if blocks.start > blocks.end || blocks.end > self.block_count() {
            return Err(invalid("block out of range"));
        }
        // Projected blocks need not be adjacent in logical order. Group
        // adjacent blocks in one bounded positional read without changing
        // checksum, row-count, ordering or callback boundaries.
        let mut buf = Vec::with_capacity(read_limit);
        let mut start = blocks.start;
        while start < blocks.end {
            let first = self.blocks[start];
            let mut size = first.length as usize;
            if size > read_limit {
                return Err(invalid("block larger than reserved read buffer"));
            }
            let mut end = start + 1;
            while end < blocks.end {
                let next = size + self.blocks[end].length as usize;
                if next > read_limit || self.blocks[end].offset != first.offset + size as u64 {
                    break;
                }
                size = next;
                end += 1;
            }
            if buf.len() < size {
                buf.resize(size, 0)
            }
            timed_read(READ_INDEX, || {
                read_exact_at_traced(&self.file, &mut buf[..size], first.offset, self.trace_slot)
            })?;
            let mut offset = 0;
            for i in start..end {
                let next = offset + self.blocks[i].length as usize;
                let n = (self.rows - i as u64 * BLOCK_ROWS).min(BLOCK_ROWS) as usize;
                // Lookahead never crosses this physical read or a gap in
                // the selected logical windows.
                visit(i, n, &buf[offset..next], &buf[offset..size])?;
                offset = next;
            }
            start = end;
        }
        Ok(())
    }
}

/// A fully checked ordered lane holds a whole logical block. A shared
/// logical frame can span one or two selected OSP donor subranges.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum TailSource {
    Plain,
    Gap,
    Shared,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Projection {
    Off,
    Local,
    Shared,
    All,
}

impl Projection {
    fn configured() -> Self {
        static GATE: std::sync::OnceLock<Projection> = std::sync::OnceLock::new();
        *GATE.get_or_init(|| match std::env::var("TL_PACKED_SOURCE").as_deref() {
            Ok("local") => Self::Local,
            Ok("shared") => Self::Shared,
            Ok("all") => Self::All,
            _ => Self::Off,
        })
    }

    fn accepts(self, bytes: &[u8]) -> bool {
        match self {
            Self::Off => false,
            Self::Local => bytes.len() != super::shared::REFERENCE,
            Self::Shared => bytes.len() == super::shared::REFERENCE,
            Self::All => true,
        }
    }
}

impl DiskIndex<3> {
    /// Ordinary V5 has its own byte mask and cursor kernels. The second
    /// reader handles only adaptive or OSP-backed indexes with CRC-32C.
    pub(super) fn supports_projected_tail(&self) -> bool {
        self.legacy_sha256.is_none()
            && match self.codec {
                Some(block_codec::Format::Adaptive | block_codec::Format::Stratified | block_codec::Format::Lagged) => true,
                Some(block_codec::Format::Rotated(_)) => self.osp.is_some(),
                _ => false,
            }
    }

    /// Input is one unverified logical block. Only a successful Some
    /// exposes out[..n]. On None discard scratch and use the ordinary
    /// decoder. Errors include both descriptor and donor integrity checks.
    pub(super) fn project_tail(
        &self,
        block: usize,
        bytes: &[u8],
        key: [TermId; 2],
        out: &mut [TermId; BLOCK_ROWS as usize],
    ) -> io::Result<Option<TailSource>> {
        self.project_with(block, bytes, key, out, None, std::iter::empty()).map(|(source, _)| source)
    }

    fn project_with<'a>(
        &self,
        block: usize,
        bytes: &[u8],
        key: [TermId; 2],
        out: &mut [TermId; BLOCK_ROWS as usize],
        mut series: Option<&mut donor::Series<'_>>,
        descriptors: impl Iterator<Item = &'a [u8]>,
    ) -> io::Result<(Option<TailSource>, donor::Credit)> {
        if !self.supports_projected_tail() {
            return Ok((None, donor::Credit::default()));
        }
        let Some(meta) = self.blocks.get(block) else {
            return Err(invalid("logical frame out of bounds"));
        };
        if bytes.len() != meta.length as usize {
            return Err(invalid("wrong logical frame length"));
        }
        self.verify_bytes(block, bytes)?;
        if self.last_keys[block][..2] != key {
            return Ok((None, donor::Credit::default()));
        }
        let codec = self.codec.ok_or_else(|| invalid("missing lane codec"))?;
        let n = (self.rows - block as u64 * BLOCK_ROWS).min(BLOCK_ROWS) as usize;
        let ids = &mut out[..n];
        let (source, saved) = if let Some(file) = &self.osp
            && bytes.len() == super::shared::REFERENCE
        {
            let (complete, reused) = donor::Series::project(
                (file, codec, key), block, bytes, ids, series.as_deref_mut(), descriptors,
            )?;
            if !complete {
                return Ok((None, reused));
            }
            (TailSource::Shared, reused)
        } else {
            match codec.ordered_lane::<2>(bytes, key, ids)? {
                None => return Ok((None, donor::Credit::default())),
                Some(true) => (TailSource::Gap, donor::Credit::default()),
                Some(false) => (TailSource::Plain, donor::Credit::default()),
            }
        };
        if ids[n - 1] != self.last_keys[block][2]
            || (block > 0 && self.last_keys[block - 1] >= [key[0], key[1], ids[0]])
        {
            return Err(invalid("wrong projected index fence"));
        }
        if source == TailSource::Shared && let Some(s) = series {
            s.commit(block, bytes, n);
        }
        Ok((Some(source), saved))
    }
}

/// Packed frames have passed CRC verification. The sink must check
/// the offsets and fence through `tail_words` before publishing them.
pub(super) enum TailFrame<'a> {
    Packed { bytes: &'a [u8], prev: Option<[TermId;3]>, last: [TermId;3] },
    Gaps(block_codec::GapMask<'a>),
    Column(&'a [TermId]),
    Replayed(certified::Interval<'a>),
    Rows(&'a [[TermId;3]]),
}

impl TailFrame<'_> {
    pub(super) fn words(self, mut add: impl FnMut(u64,u64) -> io::Result<()>) -> io::Result<()> {
        match self {
            Self::Packed { bytes, prev, last } => {
                block_codec::tail_words(bytes, prev, last, &mut add)?;
            }
            Self::Gaps(gaps) => gaps.words(&mut add)?,
            Self::Replayed(interval) => interval.words(add)?,
            Self::Column(ids) => {
                let (mut word, mut bits) = (0, 0);
                for &TermId(x) in ids {
                    if word != x >> 6 {
                        if bits != 0 { add(word, bits)?; }
                        word = x >> 6;
                        bits = 0;
                    }
                    bits |= 1 << (x & 63);
                }
                if bits != 0 { add(word, bits)?; }
            }
            Self::Rows(rows) => {
                for row in rows {
                    let x = row[2].0;
                    add(x >> 6, 1 << (x & 63))?;
                }
            }
        }
        Ok(())
    }
}

/// A projected prefix always has exact row bounds. A filter can also
/// provide the ordered subset of logical frames that could contain hits.
pub(super) enum TailRange<'a> {
    All(Range<u64>, usize),
    Filtered(Range<u64>, &'a [Range<usize>]),
}

enum Input<'a> {
    Encoded(&'a [u8], &'a [u8]),
    Boundary(Arc<Vec<[TermId; 3]>>),
    Replayed(certified::Interval<'a>),
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Boundary {
    Off,
    Partial,
    Edges,
}

impl Boundary {
    fn configured() -> Self {
        static MODE: std::sync::OnceLock<Boundary> = std::sync::OnceLock::new();
        *MODE.get_or_init(|| match std::env::var("TL_PACKED_BOUNDARY").as_deref() {
            Ok("partial") => Self::Partial,
            Ok("edges") => Self::Edges,
            _ => Self::Off,
        })
    }

    fn accepts(self, rank: usize, rows: &Range<u64>, count: u64) -> bool {
        let start = rank as u64 * BLOCK_ROWS;
        match self {
            Self::Off => false,
            Self::Partial => rows.start > start || rows.end < start.saturating_add(BLOCK_ROWS).min(count),
            Self::Edges => rank as u64 == rows.start / BLOCK_ROWS
                || rank as u64 == rows.end.saturating_sub(1) / BLOCK_ROWS,
        }
    }
}

impl From<Range<u64>> for TailRange<'_> {
    fn from(range: Range<u64>) -> Self {
        Self::All(range, READ_BYTES)
    }
}

impl DiskIndex<3> {
    /// A prefix lookup may have warmed the first and last frames. Even
    /// aligned endpoints may be resident. A miss preserves the encoded interval.
    /// Do not pin a trailing entry across other ranks or nested callbacks.
    fn visit_window(
        &self,
        mut span: Range<usize>,
        rows: &Range<u64>,
        read_limit: usize,
        boundaries: Boundary,
        proof: Option<&certified::Span<'_>>,
        visit: &mut impl FnMut(usize, usize, Input<'_>) -> io::Result<()>,
    ) -> io::Result<()> {
        if span.start > span.end || span.end > self.block_count() {
            return Err(invalid("block out of range"));
        }
        let cached = |rank: usize| {
            self.memo_lookup(self.epoch.load(Ordering::Acquire), rank as u64, Arc::clone)
                .or_else(|| match boundaries {
                    Boundary::Edges => self.peek_shared(rank as u64),
                    _ => None,
                })
        };
        if !span.is_empty() && boundaries.accepts(span.start, rows, self.rows)
            && let Some(saved) = cached(span.start)
        {
            visit(span.start, saved.len(), Input::Boundary(saved))?;
            span.start += 1;
        }
        let trailing = !span.is_empty() && boundaries.accepts(span.end - 1, rows, self.rows)
            && (self.memo_lookup(self.epoch.load(Ordering::Acquire), (span.end - 1) as u64, |_| ()).is_some()
                || (boundaries == Boundary::Edges && self.peek_shared((span.end - 1) as u64).is_some()));
        if trailing {
            span.end -= 1;
        }
        let end = span.end;
        let residual = proof.map_or_else(|| span.clone(), |p| p.trim(span.clone()));
        let replay = |rank: usize| {
            proof.and_then(|p| p.recover(rank)).map(Input::Replayed)
                .ok_or_else(|| invalid("lost checked rank"))
        };
        for rank in span.start..residual.start {
            visit(rank, BLOCK_ROWS as usize, replay(rank)?)?;
        }
        if !residual.is_empty() {
            self.visit_frames(residual.clone(), read_limit, |i, n, bytes, raw| {
                visit(i, n, Input::Encoded(bytes, raw))
            })?;
        }
        for rank in residual.end..span.end {
            visit(rank, BLOCK_ROWS as usize, replay(rank)?)?;
        }
        if trailing {
            if let Some(saved) = cached(end) {
                visit(end, saved.len(), Input::Boundary(saved))?;
            } else {
                // Clearing the cache or an intervening nested query can
                // invalidate the hint. The decoder remains authoritative.
                self.visit_frames(end..end + 1, read_limit, |i, n, bytes, raw| {
                    visit(i, n, Input::Encoded(bytes, raw))
                })?;
            }
        }
        Ok(())
    }

    /// Split the existing coalescing space between the local file and
    /// optional raw donors. Do so before admitting posting workspace.
    fn run_budget(&self) -> usize {
        if self.osp.is_some()
            && matches!(Projection::configured(), Projection::Shared | Projection::All)
        {
            donor::Series::run_budget()
        } else {
            0
        }
    }

    /// Only an uninterrupted prefix of already selected complete POS
    /// descriptors can authorize a grouped OSP read. Invalid metadata
    /// stops planning. The ordinary logical validator reports it in order.
    fn descriptors<'a>(
        &'a self, block: usize, end: u64, key: [TermId; 2], raw: &'a [u8],
    ) -> impl Iterator<Item = &'a [u8]> {
        let complete = (end / BLOCK_ROWS) as usize;
        (block..complete)
            .zip(raw.as_chunks::<{ super::shared::REFERENCE }>().0)
            .map_while(move |(rank, bytes)| {
                (self.blocks[rank].length as usize == super::shared::REFERENCE
                    && self.last_keys[rank][..2] == key
                    && self.verify_bytes(rank, bytes).is_ok())
                    .then_some(bytes.as_slice())
            })
    }

    /// Charge a posting build for the actual read cap plus its transient
    /// frame buffers. Return the cap with the row range so the reader and
    /// admission cannot choose different coalescing limits.
    pub(super) fn posting_span(
        &self,
        rows: Range<u64>,
        limit: usize,
    ) -> io::Result<(TailRange<'static>, usize)> {
        let span = (rows.start / BLOCK_ROWS) as usize..rows.end.div_ceil(BLOCK_ROWS) as usize;
        let blocks = self
            .blocks
            .get(span)
            .ok_or_else(|| invalid("bad posting range"))?;
        // Keep the normal cap on large pools. On a small pool, coalesce up
        // to an eighth of it, always allowing one legal triple frame.
        let run = self.run_budget();
        let mut cap = (limit / 8).clamp(TRIPLE_FRAME_BYTES, READ_BYTES - run);
        // Inspect at most 64 descriptors before admission. POS offsets are
        // not necessarily monotone, so an endpoint difference would be unsafe.
        if blocks.len() <= 64 {
            cap = cap.min(blocks.iter().map(|b| b.length as usize).sum());
        }
        let scratch = run + cap + self.frame_workspace();
        Ok((TailRange::All(rows, cap), scratch))
    }

    // 6 KiB logical triples and a 2 KiB projected lane. The other
    // 4 KiB cover either decoding (including the tag cursor) or
    // consumer scratch. Both decode_checked and project_with return
    // before the consumer can repack the lane. Direct gap masks can
    // coexist with a 2 KiB repack buffer but use no tag scratch.
    // Shared POS also holds two raw donors, triples and a donor lane.
    fn frame_workspace(&self) -> usize {
        (12 << 10) + if self.osp.is_some() { 22 << 10 } else { 0 }
    }

    /// Both admission and filtered reads use this cap. The ordinary
    /// directory establishes contiguous offsets during open. A subwindow
    /// can never exceed the full prefix's enclosing frame span. Keep the
    /// old cap on permuted POS and whenever the V5 fetch planner can run.
    fn target_cap(&self, span: Range<usize>) -> usize {
        static CLIP: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
        if !*CLIP.get_or_init(|| std::env::var("TL_PACKED_TARGET_LIMIT").as_deref() == Ok("span"))
            || self.projected || (self.supports_lanes() && fetch::configured().is_some())
        {
            return READ_BYTES;
        }
        let Some(blocks) = self.blocks.get(span) else { return READ_BYTES };
        let (Some(first), Some(last)) = (blocks.first(), blocks.last()) else { return READ_BYTES };
        let length = last.offset + u64::from(last.length) - first.offset;
        length.min(READ_BYTES as u64) as usize
    }

    /// A target can stage a read plan only for an unshared V5 index.
    /// In the other layouts the donor run shares the primary capacity.
    pub(super) fn filtered_workspace(&self, rows: &Range<u64>) -> usize {
        let span = (rows.start / BLOCK_ROWS) as usize..rows.end.div_ceil(BLOCK_ROWS) as usize;
        let staged = if self.supports_lanes() { fetch::staged_bytes(span.len()) } else { 0 };
        self.target_cap(span) + self.frame_workspace() + staged
    }

    /// Project a two-column prefix one checked frame at a time.
    /// Boundary frames use either the ordinary validator or its previously
    /// checked output in the selected cache.
    pub(super) fn fold_frames<'a>(
        &self, prefix: [TermId; 2], span: impl Into<TailRange<'a>>, direct: bool,
        marks: Option<&Marks>, check: &dyn Fn(),
        mut accept: impl FnMut(TailFrame<'_>) -> io::Result<()>,
    ) -> io::Result<usize> {
        let (range, windows, read_limit) = match span.into() {
            TailRange::All(rows, cap) => (rows, None, cap),
            TailRange::Filtered(rows, windows) => {
                let span = (rows.start / BLOCK_ROWS) as usize..rows.end.div_ceil(BLOCK_ROWS) as usize;
                (rows, Some(windows), self.target_cap(span))
            }
        };
        let mut decoded = Vec::new();
        let mut direct_frames = 0;
        let mut work = access::Work::start();
        let projection = if direct && self.supports_projected_tail() {
            Projection::configured()
        } else {
            Projection::Off
        };
        static GAP_MASK: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
        let gap_mask = projection != Projection::Off
            && matches!(self.codec, Some(block_codec::Format::Adaptive | block_codec::Format::Stratified | block_codec::Format::Lagged))
            && *GAP_MASK.get_or_init(|| std::env::var("TL_PACKED_GAPS").as_deref() == Ok("words"));
        let mut series = match (&self.osp, self.codec, projection) {
            (Some(file), Some(codec), Projection::Shared | Projection::All) => {
                donor::Series::configured(file, codec, prefix)
            }
            _ => None,
        };
        let read_limit = read_limit.min(READ_BYTES - self.run_budget());
        let mut lane = [TermId(0); BLOCK_ROWS as usize];
        let blocks = (range.start / BLOCK_ROWS) as usize..range.end.div_ceil(BLOCK_ROWS) as usize;
        let mut expected = None;
        let boundaries = if direct && !range.is_empty() { Boundary::configured() } else { Boundary::Off };
        let proof = marks.and_then(|m| m.span(self.instance, &self.last_keys, &range, prefix, check));
        let mut visit = |i: usize, n: usize, input: Input<'_>| {
            if expected != Some(i) || i.is_multiple_of(16) { check() }
            expected = Some(i + 1);
            let base = i as u64 * BLOCK_ROWS;
            let lo = range.start.saturating_sub(base) as usize;
            let hi = (range.end - base).min(n as u64) as usize;
            timed_read(READ_INDEX, || {
                let (bytes, raw) = match input {
                    Input::Encoded(bytes, raw) => (bytes, raw),
                    Input::Replayed(interval) => {
                        accept(TailFrame::Replayed(interval))?;
                        if let Some(work) = &mut work {
                            work.certified(interval.source(), true);
                        }
                        return Ok(());
                    }
                    Input::Boundary(rows) => {
                        if n != (self.rows - base).min(BLOCK_ROWS) as usize || lo >= hi {
                            return Err(invalid("wrong memoized endpoint"));
                        }
                        for (dest, row) in lane.iter_mut().zip(&rows[lo..hi]) {
                            if row[..2] != prefix {
                                return Err(invalid("unexpected tail prefix"));
                            }
                            *dest = row[2];
                        }
                        // Neither a thread-local borrow nor an Arc to the
                        // decoded block crosses the consumer callback.
                        drop(rows);
                        accept(TailFrame::Column(&lane[..hi - lo]))?;
                        if let Some(work) = &mut work {
                            work.boundary(n, hi - lo, self.blocks[i].length as usize);
                        }
                        return Ok(());
                    }
                };
                let attempted = lo == 0 && hi == n && projection.accepts(bytes);
                let mut credit = donor::Credit::default();
                let delivered = if direct && lo == 0 && hi == BLOCK_ROWS as usize
                    && self.supports_lanes()
                    && self.validation.allows_packed(i, &self.last_keys)
                    && block_codec::plain_tail(bytes, self.last_keys[i][2])
                {
                    self.verify_bytes(i, bytes)?;
                    let last = self.last_keys[i];
                    if last[..2] != prefix { return Err(invalid("unexpected tail prefix")) }
                    let prev = i.checked_sub(1).map(|j| self.last_keys[j]);
                    accept(TailFrame::Packed { bytes, prev, last })?;
                    direct_frames += 1;
                    access::Delivery::Mask
                } else if attempted && gap_mask && block_codec::GapMask::accepts(bytes) {
                    self.verify_bytes(i, bytes)?;
                    let prev = i.checked_sub(1).map(|j| self.last_keys[j]);
                    let gaps = block_codec::GapMask::open(bytes, n, prefix, prev, self.last_keys[i])?;
                    let (width, anchors) = gaps.profile();
                    accept(TailFrame::Gaps(gaps))?;
                    access::Delivery::Gaps(width, anchors)
                } else if attempted
                    && let Some(source) = (match series.as_deref_mut() {
                        Some(s) => {
                            let descriptors = self.descriptors(i, range.end, prefix, raw);
                            let (kind, saved) = self.project_with(i, bytes, prefix, &mut lane, Some(s), descriptors)?;
                            credit = saved;
                            kind
                        }
                        None => self.project_tail(i, bytes, prefix, &mut lane)?,
                    })
                {
                    accept(TailFrame::Column(&lane[..n]))?;
                    access::Delivery::Lane(source)
                } else {
                    self.decode_checked(i, n, bytes, &mut decoded)?;
                    let slice = &decoded[lo..hi];
                    if slice.iter().any(|row| row[..2] != prefix) { return Err(invalid("unexpected tail prefix")) }
                    accept(TailFrame::Rows(slice))?;
                    access::Delivery::Rows
                };
                if bytes.len() == super::shared::REFERENCE && n == BLOCK_ROWS as usize
                    && let Some(proof) = &proof
                    && let Some(source) = (match &delivered {
                        access::Delivery::Rows => proof.publish(i, |j| decoded[j][2]),
                        access::Delivery::Lane(TailSource::Shared) => proof.publish(i, |j| lane[j]),
                        _ => None,
                    })
                    && let Some(work) = work.as_mut()
                {
                    work.certified(source, false);
                }
                if let Some(work) = work.as_mut() {
                    work.add(bytes, n, hi - lo, attempted, delivered, credit);
                }
                Ok(())
            })
        };
        if let Some(selected) = windows {
            let mut next = blocks.start;
            for window in selected {
                if window.start < next || window.start > window.end || window.end > blocks.end {
                    return Err(invalid("invalid projected frame selection"));
                }
                next = window.end;
            }
            let grouped = self.supports_lanes()
                && fetch::read(
                    &self.blocks,
                    selected,
                    fetch::configured(),
                    |offset, bytes| timed_read(READ_INDEX, || {
                        read_exact_at_traced(&self.file, bytes, offset, self.trace_slot)
                    }),
                    |rank, bytes| {
                        let n = (self.rows - rank as u64 * BLOCK_ROWS).min(BLOCK_ROWS) as usize;
                        visit(rank, n, Input::Encoded(bytes, &[]))
                    },
                )?;
            if !grouped {
                for window in selected.iter().filter(|r| !r.is_empty()) {
                    self.visit_window(window.clone(), &range, read_limit, boundaries, proof.as_ref(), &mut visit)?;
                }
            }
        } else {
            self.visit_window(blocks, &range, read_limit, boundaries, proof.as_ref(), &mut visit)?;
        }
        if let Some(work) = work { work.report() }
        Ok(direct_frames)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::disk_index::{IndexVersion, write_index_format, write_index_v2};
    use std::io::ErrorKind;

    #[test]
    fn coalesced_reads_validate_each_block_and_short_tail_in_every_version() {
        let dir = std::env::temp_dir().join(format!("rdf-batched-scan-{}", std::process::id()));
        std::fs::create_dir(&dir).unwrap();
        let path = dir.join("index");
        let rows: Vec<_> = (1..=37_011u64)
            .map(|i| {
                [
                    TermId(i),
                    // An affine sequence fits one delta even at 64-bit
                    // width. Vary the step so every format crosses the
                    // coalesced-read boundary verified below.
                    TermId((i * i).wrapping_mul(0x9e37_79b9_7f4a_7c15)),
                    TermId(!i),
                ]
            })
            .collect();
        for version in [
            None,
            Some(IndexVersion::V3),
            Some(IndexVersion::V4),
            Some(IndexVersion::V5(block_codec::Packing::Standard)),
            Some(IndexVersion::V5(block_codec::Packing::Fast)),
            Some(IndexVersion::V6(block_codec::Policy::All)),
            Some(IndexVersion::V17),
            Some(IndexVersion::V18),
        ] {
            let mut bytes = Vec::new();
            match version {
                Some(v) => write_index_format(
                    &mut bytes,
                    rows.len() as u64,
                    rows.iter().copied().map(Ok),
                    v,
                )
                .unwrap(),
                None => write_index_v2(&mut bytes, rows.iter().copied()).unwrap(),
            }
            assert!(bytes.len() > 256 << 10);
            std::fs::write(&path, &bytes).unwrap();
            let index = DiskIndex::<3>::open(&path).unwrap();
            use block_codec::{Format, Packing};
            match version {
                Some(IndexVersion::V5(_)) => {
                    let opt_in = std::env::var_os("TL_FAST_V5").as_deref() == Some("1".as_ref());
                    let selected = if opt_in {
                        Packing::Fast
                    } else {
                        Packing::Standard
                    };
                    assert!(index.codec == Some(Format::Rotated(selected)));
                }
                Some(IndexVersion::V6(_)) => assert!(index.codec == Some(Format::Adaptive)),
                Some(IndexVersion::V17) => assert!(index.codec == Some(Format::Stratified)),
                Some(IndexVersion::V18) => assert!(index.codec == Some(Format::Lagged)),
                Some(IndexVersion::V4) => {
                    assert!(index.codec == Some(Format::Rotated(Packing::Standard)))
                }
                _ => (),
            }
            let end = index.block_count();
            let mut next = BLOCK_ROWS as usize;
            index
                .visit_uncached(1..end, |block| {
                    assert_eq!(block, &rows[next..next + block.len()]);
                    next += block.len();
                    Ok(())
                })
                .unwrap();
            assert_eq!(next, rows.len());
            assert!(
                index
                    .cache
                    .iter()
                    .all(|shard| shard.read().unwrap().entries.is_empty())
            );
            assert!(index.visit_uncached(end..end + 1, |_| Ok(())).is_err());
            let err = index
                .visit_uncached(0..end, |_| Err(io::ErrorKind::Interrupted.into()))
                .unwrap_err();
            assert_eq!(err.kind(), ErrorKind::Interrupted);

            let middle = end / 2;
            let at = index.blocks[middle].offset as usize;
            bytes[at] ^= 1;
            std::fs::write(&path, &bytes).unwrap();
            let mut seen = 0;
            let err = index
                .visit_uncached(0..end, |_| {
                    seen += 1;
                    Ok(())
                })
                .unwrap_err();
            assert_eq!(err.kind(), ErrorKind::InvalidData);
            assert_eq!(seen, middle);
            bytes[at] ^= 1;
            let last = index.blocks.last().unwrap();
            let tail = (last.offset + u64::from(last.length) - 1) as usize;
            std::fs::write(&path, &bytes[..tail]).unwrap();
            assert_eq!(
                index.visit_uncached(0..end, |_| Ok(())).unwrap_err().kind(),
                ErrorKind::UnexpectedEof
            );
        }
        std::fs::remove_file(path).unwrap();
        std::fs::remove_dir(dir).unwrap();
    }
}
