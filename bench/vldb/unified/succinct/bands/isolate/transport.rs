//! Traverse a split image in either direction without a row × column
//! probe loop. Both directions walk the moved incidences in code order.
mod functions;
#[cfg(test)]
mod tests;
use super::{Bands, Bits, Column, Detached, Span, Work};

type Leaf<'a> = dyn FnMut(u32, &mut [u32], &mut Work) -> bool + 'a;

impl Bands {
    /// The auxiliary plane holds either all incoming PS tags or all
    /// direct hits, whichever fits. A whole-axis bound covers every
    /// predicate subrange without speculatively invoking the sink.
    pub(in super::super::super) fn carry_admitted(
        &self,
        rows: &Span,
        edges: usize,
        scratch: usize,
        w: &mut Work,
    ) -> bool {
        let Some(part) = self.detached() else {
            return true;
        };
        if rows.len() <= scratch {
            return true;
        }
        let residual = if rows.len() == part.rows {
            part.inner.edges()
        } else {
            part.inner.weight(part.internal(rows, w), w)
        };
        edges - residual <= scratch
    }
}

impl Detached {
    fn span(&self, c: &Column, rows: &Span, w: &mut Work) -> Span {
        if rows.len() == self.support.universe(self.rows) {
            0..c.hits.len()
        } else {
            c.hits.map(rows.clone(), w)
        }
    }

    /// Place the direct occurrences against the far end. Iterate columns
    /// backwards but preserve increasing PS order within each run.
    fn gather(
        &self,
        rows: &Span,
        base: usize,
        input: &[u32],
        output: &mut [u32],
        w: &mut Work,
    ) -> usize {
        if rows.is_empty() {
            return 0;
        }
        let mut start = output.len();
        for c in self.columns.iter().rev() {
            w.read_bytes += 8;
            let span = self.span(c, rows, w);
            start -= span.len();
            let mut at = start;
            c.hits.owners(span, w, |row, w| {
                output[at] = input[self.logical(row, w) - base];
                at += 1;
            });
        }
        let n = output.len() - start;
        w.buffered += n as u64;
        w.sorted += n as u64;
        n
    }

    pub(in super::super) fn carry(
        &self,
        rows: Span,
        tags: &mut [u32],
        tmp: &mut [u32],
        w: &mut Work,
        emit: &mut Leaf,
    ) -> bool {
        if rows.is_empty() {
            return true;
        }
        let kept = self.live.map(&rows, w);
        let local = self.direct(&rows, w);
        let save = rows.len() <= tmp.len();
        let mass = if save {
            tmp[..rows.len()].copy_from_slice(&tags[..rows.len()]);
            w.buffered += rows.len() as u64;
            let (owners, free) = tmp.split_at_mut(rows.len());
            self.gather_adaptive((&local, rows.start), owners, tags, free, w)
        } else if self.lanes.count() != 0 {
            let boundary = tmp.len() - self.lanes.mass(&local, w);
            let (free, direct) = tmp.split_at_mut(boundary);
            self.gather_adaptive((&local, rows.start), tags, direct, free, w)
        } else {
            self.gather(&local, rows.start, tags, tmp, w)
        };
        let split = tags.len() - mass;
        if !kept.is_empty() {
            let mut live = self.live.cursor(kept.start, w);
            for i in 0..kept.len() {
                let from = live.next(w) - rows.start;
                // When input and output coincide this is compaction.
                debug_assert!(from >= i);
                tags[i] = if save { tmp[from] } else { tags[from] };
            }
            w.buffered += kept.len() as u64;
        }
        let (inner, direct) = tags.split_at_mut(split);
        if !save {
            direct.copy_from_slice(&tmp[tmp.len() - mass..]);
            w.buffered += mass as u64;
        }
        let (mut i, mut pos) = (
            if local.is_empty() {
                self.columns.len()
            } else {
                0
            },
            0,
        );
        let mut advance = |stop: usize, w: &mut Work, send: &mut Leaf| {
            while let Some(c) = self.columns.get(i) {
                w.read_bytes += 8;
                if c.code >= stop {
                    break;
                }
                i += 1;
                let begin = pos;
                pos += self.span(c, &local, w).len();
                if pos != begin && !send(c.code as u32, &mut direct[begin..pos], w) {
                    return false;
                }
            }
            true
        };
        if !kept.is_empty()
            && !self
                .inner
                .carry_forks(kept, inner, tmp, w, &mut |code, run, w| {
                    advance(code as usize, w, emit) && emit(code, run, w)
                })
        {
            return false;
        }
        advance(usize::MAX, w, emit)
    }

    /// Peak slots for restoring the residual, interleaving direct rows,
    /// then combining each row's two sorted spans. The old delimiter
    /// is dropped before the per-row merge buffer is allocated.
    fn peak(&self) -> usize {
        let n = self.edges;
        let r = self.inner.edges();
        let old = if self.inner.is_forked() {
            (Bits::stream_bytes(r) / 4) as usize
        } else {
            0
        };
        let marks = (Bits::stream_bytes(n) / 4) as usize;
        let merge = if r == 0 { 0 } else { self.columns.len() };
        n + (r / 2 + 2 * old).max(self.rows + marks + old.max(merge))
    }

    pub(in super::super) fn restore(
        &self,
        budget: usize,
        w: &mut Work,
    ) -> Option<(Vec<u32>, Bits, usize)> {
        self.restore_with(budget, self.lanes.count() != 0 && functions::route().1, w)
    }

    fn restore_with(
        &self,
        budget: usize,
        bulk: bool,
        w: &mut Work,
    ) -> Option<(Vec<u32>, Bits, usize)> {
        let n = self.edges;
        let r = self.inner.edges();
        if n > u32::MAX as usize || budget < self.peak() {
            return None;
        }
        let (mut values, old) = if let Some(flat) = self.inner.flat() {
            let mut values = vec![0; n];
            flat.restore_into(&mut values[..r], &mut vec![0; r / 2], w);
            (values, None)
        } else {
            let (values, cuts, _) = self.inner.restore_reserved(n, budget, w)?;
            (values, Some(cuts))
        };
        let mut cursor = vec![0u32; self.rows];
        let d = self.support.universe(self.rows);
        let bulk = bulk
            && (self.lanes.vertical()
                || self.lanes.shifted()
                || budget >= n + self.rows + (Bits::stream_bytes(n) / 4) as usize + d + d / 2);
        if bulk {
            for i in 0..d {
                cursor[self.logical(i, w)] = self.lanes.count() as u32;
            }
            w.buffered += (self.rows + d) as u64;
            if self.lanes.shifted() {
                for lane in self.lanes.indices() {
                    let super::lanes::Function::Shifted(v) = lane else {
                        unreachable!()
                    };
                    v.corrections(w, |i, degree, w| {
                        let r = self.logical(i, w);
                        cursor[r] = cursor[r] - 1 + degree as u32;
                        w.buffered += 1;
                    });
                }
            }
        } else {
            for c in &self.columns {
                w.read_bytes += 8;
                c.hits.owners(0..c.hits.len(), w, |row, w| {
                    cursor[self.logical(row, w)] += 1
                });
            }
            w.buffered += (self.rows + n - r) as u64;
        }
        let cuts = self.insert_gaps(&mut values, &mut cursor, old.as_ref(), w);
        drop(old);
        if bulk {
            self.restore_lanes(&mut values, &mut cursor, &cuts, w);
        } else {
            for c in &self.columns {
                w.read_bytes += 8;
                c.hits.owners(0..c.hits.len(), w, |row, w| {
                    let row = self.logical(row, w);
                    values[cursor[row] as usize] = c.code as u32;
                    cursor[row] += 1;
                });
            }
        }
        w.buffered += (2 * (n - r)) as u64;
        w.sorted += (n - r) as u64;
        if r > 0 {
            let mut tmp = vec![0; self.columns.len()];
            let mut i = 0;
            cuts.runs(0..n, &mut Work::default(), |run, _| {
                let middle = cursor[i] as usize - run.start;
                i += 1;
                combine(&mut values[run], middle, &mut tmp, w);
                true
            });
        }
        Some((values, cuts, budget - (Bits::stream_bytes(n) / 4) as usize))
    }

    /// Evacuate the retained stream to the right. Every prefix expands
    /// by at most the total number of detached occurrences, so copying
    /// each retained run left cannot overwrite any unvisited source.
    fn insert_gaps(
        &self,
        values: &mut [u32],
        cursor: &mut [u32],
        old: Option<&Bits>,
        w: &mut Work,
    ) -> Bits {
        let n = self.edges;
        let r = self.inner.edges();
        let gap = n - r;
        values.copy_within(..r, gap);
        let mut words = vec![0u64; n.div_ceil(64)];
        let mut row = 0;
        let mut out = 0;
        let mut advance = |end: usize, kept: usize| {
            for d in &mut cursor[row..end] {
                words[out / 64] |= 1 << (out % 64);
                let direct = *d as usize;
                *d = out as u32;
                out += direct;
            }
            row = end;
            out += kept;
            out - kept
        };
        if r != 0 {
            let mut stream = self.live.cursor(0, w);
            let mut scan = Work::default();
            old.unwrap_or_else(|| self.inner.starts())
                .runs(0..r, &mut scan, |run, _| {
                    let dst = advance(stream.next(w) + 1, run.len());
                    debug_assert!(dst <= gap + run.start);
                    values.copy_within(gap + run.start..gap + run.end, dst);
                    true
                });
            if old.is_none() {
                w.read_bytes += scan.read_bytes;
            }
        }
        let end = advance(self.rows, 0);
        debug_assert_eq!(end, n);
        w.buffered += (2 * r + self.rows + n + n.div_ceil(512)) as u64;
        Bits::from_words(n, words)
    }
}

/// Evacuating the direct prefix is bounded by the number of columns,
/// even for a logical PS row containing every residual label.
fn combine(values: &mut [u32], middle: usize, tmp: &mut [u32], w: &mut Work) {
    if middle == 0 || middle == values.len() || values[middle - 1] < values[middle] {
        return;
    }
    tmp[..middle].copy_from_slice(&values[..middle]);
    let (mut out, mut left, mut right) = (0, 0, middle);
    while left < middle {
        values[out] = if right == values.len() || tmp[left] < values[right] {
            left += 1;
            tmp[left - 1]
        } else {
            right += 1;
            values[right - 1]
        };
        out += 1;
    }
    w.buffered += (middle + out) as u64;
    w.sorted += values.len() as u64;
}
