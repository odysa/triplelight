//! Buy the retained object component once. A source cursor can then
//! request arbitrary residual rows without repeating predicate routing.
//! Quote every immutable word of the inverse, including discarded rows.
use super::super::credit::{Quote, Report};
use super::{Bands, Bits, Clip, Work};

fn plane(n: usize) -> u64 {
    8 * n.div_ceil(64) as u64
}

impl Bands {
    fn book(&self) -> Option<Clip<'_>> {
        self.clip().or_else(|| self.branch().and_then(|b| b.clip()))
    }

    /// No payload access during pricing. Marker vectors on intermediate
    /// levels are built in RAM and can overlap only their immediate child.
    pub(in super::super) fn report_quote(&self) -> Quote {
        let n = self.edges();
        let m = self.axis().ones();
        debug_assert!(n <= u32::MAX as usize && m <= n);
        let mut reads = self.labels.remaining() as u64 * plane(n);
        if let Some(clip) = self.book() {
            reads += plane(clip.last_len());
        }
        let mut marks = 0;
        if let Some(tree) = self.tree().filter(|x| !x.levels.is_empty()) {
            for level in &tree.levels {
                reads += level.merge_bound(level.shape().0);
            }
            marks = Bits::stream_bytes(n) as usize;
            if self.starts.len() != 0 {
                // First split select, then each of two unaligned runs
                // in blocks of up to 64 markers (at most two words).
                reads += 512 + 16 * (n.div_ceil(64) as u64 + 2);
            }
        } else if m != n {
            reads += plane(n);
        }
        let cuts = if n == m { 0 } else { 4 * (m + 1) };
        let held = 4 * n + cuts;
        let peak = (4 * (n + n / 2) + 2 * marks).max(held + marks);
        Quote {
            reads,
            peak,
            held,
            edges: n,
        }
    }

    /// Each high-level packet merge restores an ordered binary digit.
    /// The clipped codebook decodes these digits only after the final
    /// merge. The periodic leaf book also decodes higher repetitions.
    pub(in super::super) fn buy_report(&self, w: &mut Work) -> Report {
        let n = self.edges();
        let mut values = vec![0u32; n];
        let mut tmp = vec![0; n / 2];
        let book = self.book();
        if let Some(clip) = &book {
            clip.restore_codes(&mut values, &mut tmp, w);
        } else {
            self.labels.restore_into(&mut values, &mut tmp, w);
        }
        let mut marks = None;
        if let Some(tree) = self.tree() {
            let stored = (self.starts.len() != 0).then_some(&self.starts);
            for (step, level) in tree.levels.iter().rev().enumerate() {
                let mut charged = Work::default();
                let cuts = marks.as_ref().or(stored);
                let parent = level.merge_runs(
                    &mut values,
                    &mut tmp,
                    cuts,
                    1 << (tree.suffix + step),
                    w,
                    &mut charged,
                );
                if step == 0 {
                    w.read_bytes += charged.read_bytes;
                }
                marks = Some(parent);
            }
        }
        drop(tmp);
        if let Some(clip) = book {
            clip.decode_codes(&mut values, w);
        }
        let offsets = if n == self.axis().ones() {
            vec![]
        } else if let Some(cuts) = marks {
            let mut local = Work::default();
            let out = cuts.cuts(&mut local);
            w.buffered += local.buffered;
            out
        } else {
            self.starts.cuts(w)
        };
        Report::new(values, offsets)
    }
}
