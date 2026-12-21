//! Validate the whole grant before pinning a destination. A contiguous
//! owner span can exclude IDs only in its two endpoint frames.
use super::super::words;
use super::{
    BLOCK_ROWS, Coverage, Demand, Ordering, Scan, SourceWords, TailRange, TermId, invalid, trace,
    tracing,
};
use std::{io, ops::Range};

// At most 255 rows precede the first qualifying ID, and at most 256
// follow the upper endpoint. Two u64 IDs cost one staging word pair.
const EDGE_IDS: usize = 2 * BLOCK_ROWS as usize;

impl Scan<'_> {
    pub(super) fn deferred(
        &self,
        full: &Range<u64>,
        ends: [TermId; 2],
        clipped: bool,
        check: &dyn Fn(),
        batch: &mut impl SourceWords,
    ) -> io::Result<Option<usize>> {
        let count = full.end - full.start;
        let Some(pool) = self.index.coverage_pool(count, Demand::Capture(ends, None)) else {
            trace("refused", 0);
            return Ok(None);
        };
        if words::dense_span(ends[0], ends[1], count).is_none() {
            trace("refused", 0);
            return Ok(None);
        }
        // The only work performed while pinned is bounded mask transfer.
        // Release even an incomplete prior pin before invoking the reader.
        let (prior, generation) = {
            let directory = pool.resident()?;
            (directory.pin(self.key, full, true)?, directory.generation())
        };
        if let Some(data) = prior.filter(|p| self.complete(p)) {
            trace("hit", 0);
            let direct = self.replay(&data, &|| {}, batch)?;
            drop(data);
            check();
            return Ok(Some(direct));
        }

        let mut outside = Vec::new();
        if clipped
            && (outside.try_reserve_exact(EDGE_IDS).is_err() || outside.capacity() != EDGE_IDS)
        {
            trace("refused", 0);
            return Ok(None);
        }
        self.report(false);
        let mut frames = 0;
        let direct = self.index.fold_tail(
            self.key,
            TailRange::All(self.rows.clone(), self.cap),
            true,
            check,
            |frame| {
                frames += 1;
                frame.words(|word, bits| {
                    let kept = batch.include(word, bits)?;
                    let mut removed = bits & !kept;
                    while removed != 0 {
                        if outside.len() == outside.capacity() || outside.len() >= EDGE_IDS - 1 {
                            return Err(invalid("too many excluded source rows"));
                        }
                        let id = (word << 6) | u64::from(removed.trailing_zeros());
                        outside.push(TermId(id));
                        removed &= removed - 1;
                    }
                    Ok(())
                })
            },
        )?;
        let selected = batch.selected();
        let rows = self.rows.end - self.rows.start;
        let visible: u64 = selected
            .iter()
            .map(|(_, bits)| u64::from(bits.count_ones()))
            .sum();
        if frames != self.ranks.len() || visible + outside.len() as u64 != rows {
            return Err(invalid("incomplete source reconstruction"));
        }
        check();

        // The ordinary answer is complete even if retention has become
        // unaffordable or a cache clear advanced the generation.
        let demand = Demand::Capture(ends, Some(generation));
        let published = if let Some(data) = self.index.admit_coverage(self.key, full, demand)? {
            data.commit(self.ranks.clone(), selected, &outside)?;
            true
        } else {
            trace("refused", 0);
            false
        };
        if tracing() {
            let state = if published { "stored" } else { "skipped" };
            let excluded = outside.len();
            let staging = outside.capacity() * size_of::<TermId>();
            eprintln!(
                "packed_source_commit state={state} rows={rows} visible={visible} excluded={excluded} staging={staging}"
            );
        }
        Ok(Some(direct))
    }
}

impl Coverage {
    fn commit(
        &self,
        ranks: Range<usize>,
        selected: &[(u64, u64)],
        outside: &[TermId],
    ) -> io::Result<()> {
        let excluded = outside.iter().map(|id| (id.0 >> 6, 1u64 << (id.0 & 63)));
        let words = selected.iter().copied().chain(excluded);
        if words
            .clone()
            .any(|(word, bits)| bits == 0 || self.offset(word).is_none())
        {
            return Err(invalid("invalid reconstructed source word"));
        }
        // All owner data has been validated before the first mutation.
        // A single word may receive contributions from neighboring owners.
        for (word, bits) in words {
            self.masks[(word - self.base) as usize].fetch_or(bits, Ordering::Relaxed);
        }
        for rank in ranks {
            let (flags, bit) = self.flag(rank);
            flags.fetch_or(bit, Ordering::Release);
        }
        Ok(())
    }
}
