//! One ordered subject lane, scoped to a fold of a single POS key on a
//! single file. Only a checked, immediately adjacent donor can be reused.
use super::{BLOCK_ROWS, TermId, block_codec, invalid};
use crate::disk_index::shared::{Run, Seam, visit_projection};
use std::{fs::File, io, sync::OnceLock};

const ROWS: usize = BLOCK_ROWS as usize;

#[derive(Clone, Copy)]
enum Policy {
    Carry,
    Run,
}

fn policy() -> Option<Policy> {
    static MODE: OnceLock<Option<Policy>> = OnceLock::new();
    *MODE.get_or_init(|| match std::env::var("TL_PACKED_DONOR").as_deref() {
        Ok("carry") => Some(Policy::Carry),
        Ok("run") => Some(Policy::Run),
        _ => None,
    })
}

/// The two savings can refer to the same first donor. Accounting decides
/// whether a raw overlap adds any bytes beyond a verified lane carry.
#[derive(Debug, Default, PartialEq, Eq)]
pub(super) struct Credit {
    pub(super) lane: usize,
    pub(super) overlap: usize,
}

pub(super) struct Series<'a> {
    file: &'a File,
    codec: block_codec::Format,
    key: [TermId; 2],
    lane: [TermId; ROWS],
    next: Option<Seam>,
    run: Option<Run>,
}

// Same 22 KiB reserve as an ordinary shared projection. Two raw donors,
// one decoded fallback frame and the entire continuation object fit. An
// optional run borrows payload space from the logical read buffer budget.
const _: () = assert!(2 * (27 + ROWS * 24) + ROWS * 24 + size_of::<Series>() <= 22 << 10);

impl<'a> Series<'a> {
    pub(super) fn run_budget() -> usize {
        if matches!(policy(), Some(Policy::Run)) {
            Run::CAP
        } else {
            0
        }
    }

    pub(super) fn configured(
        file: &'a File,
        codec: block_codec::Format,
        key: [TermId; 2],
    ) -> Option<Box<Self>> {
        let mode = policy()?;
        let mut series = Box::new(Self::new(file, codec, key));
        if matches!(mode, Policy::Run) {
            series.run = Some(Run::default());
        }
        Some(series)
    }

    fn new(file: &'a File, codec: block_codec::Format, key: [TermId; 2]) -> Self {
        Self {
            file,
            codec,
            key,
            lane: [TermId(0); ROWS],
            next: None,
            run: None,
        }
    }

    /// Inspect the already-checked seam without consuming it. The actual
    /// projection makes the identical decision when it consumes the seam.
    fn stage<'b>(
        &mut self,
        block: usize,
        descriptors: impl Iterator<Item = &'b [u8]>,
    ) -> io::Result<usize> {
        let Some(run) = &mut self.run else {
            return Ok(0);
        };
        let mut descriptors = descriptors.peekable();
        let omit_first = self
            .next
            .as_ref()
            .and_then(|seam| seam.resume(block, descriptors.peek()?, ROWS))
            .is_some();
        run.stage(self.file, block, omit_first, descriptors)
    }

    // Keep a standalone stack buffer out of the path that already owns a
    // continuation. This is also the path for individual frame probes.
    #[inline(never)]
    fn single(
        file: &'a File,
        codec: block_codec::Format,
        key: [TermId; 2],
        bytes: &[u8],
        ids: &mut [TermId],
    ) -> io::Result<(bool, usize)> {
        Self::new(file, codec, key).read(0, bytes, ids)
    }

    fn matches(&self, file: &File, codec: block_codec::Format, key: [TermId; 2]) -> bool {
        std::ptr::eq(file, self.file) && codec == self.codec && key == self.key
    }

    /// One operation owns both eligibility decisions and accounts for
    /// them together. A standalone probe never opens or inherits a run.
    pub(super) fn project<'b>(
        origin: (&File, block_codec::Format, [TermId; 2]),
        block: usize,
        bytes: &[u8],
        ids: &mut [TermId],
        series: Option<&mut Self>,
        descriptors: impl Iterator<Item = &'b [u8]>,
    ) -> io::Result<(bool, Credit)> {
        let (file, codec, key) = origin;
        let Some(this) = series else {
            let (ok, _) = Series::single(file, codec, key, bytes, ids)?;
            return Ok((ok, Credit::default()));
        };
        if !this.matches(file, codec, key) {
            return Err(invalid("mismatched shared projection"));
        }
        let overlap = this.stage(block, descriptors)?;
        let (ok, lane) = this.read(block, bytes, ids)?;
        Ok((ok, Credit { lane, overlap }))
    }

    /// Return projection success and bytes omitted during this call. A
    /// mixed second donor can still save the read of a verified first one.
    fn read(
        &mut self,
        block: usize,
        bytes: &[u8],
        ids: &mut [TermId],
    ) -> io::Result<(bool, usize)> {
        let continuation = self
            .next
            .take()
            .and_then(|s| s.resume(block, bytes, ids.len()));
        let mut filled = 0;
        let (descriptor, n, saved) = if let Some((ref second, skip, reused)) = continuation {
            // The previous callback decoded and authenticated this whole
            // donor for the same key. Keep its suffix in private scratch
            // until the next donor and the POS fences also pass.
            filled = ROWS - skip;
            ids[..filled].copy_from_slice(&self.lane[skip..]);
            (&second[..], skip, reused)
        } else {
            (bytes, ids.len(), 0)
        };
        let mut mixed = false;
        let visit = |frame: &[u8], count: usize, selected: std::ops::Range<usize>| {
            if mixed
                || self
                    .codec
                    .ordered_lane::<1>(frame, self.key, &mut self.lane[..count])?
                    .is_none()
            {
                mixed = true;
                return Ok(());
            }
            let part = &self.lane[selected];
            if filled != 0 && ids[filled - 1] >= part[0] {
                return Err(invalid("unordered OSP donor boundary"));
            }
            ids[filled..filled + part.len()].copy_from_slice(part);
            filled += part.len();
            Ok(())
        };
        match &self.run {
            Some(run) => run.visit(self.file, block, descriptor, n, visit)?,
            None => visit_projection(self.file, descriptor, n, visit)?,
        }
        if !mixed && filled != ids.len() {
            return Err(invalid("incomplete shared lane"));
        }
        Ok((!mixed, saved))
    }

    pub(super) fn commit(&mut self, block: usize, bytes: &[u8], n: usize) {
        self.next = Seam::after(block, bytes, n);
    }
}

#[cfg(test)]
mod tests;
