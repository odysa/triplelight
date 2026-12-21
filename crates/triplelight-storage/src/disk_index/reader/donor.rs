//! One ordered subject lane, scoped to a fold of a single POS key on a
//! single file. Only a checked, immediately adjacent donor can be reused.
use super::{BLOCK_ROWS, TermId, block_codec, invalid};
use crate::disk_index::shared::{Seam, visit_projection};
use std::{fs::File, io, sync::OnceLock};

const ROWS: usize = BLOCK_ROWS as usize;

pub(super) struct Series<'a> {
    file: &'a File,
    codec: block_codec::Format,
    key: [TermId; 2],
    lane: [TermId; ROWS],
    next: Option<Seam>,
}

// Same 22 KiB reserve as an ordinary shared projection. Two raw donors,
// one decoded fallback frame and the entire continuation object fit.
const _: () = assert!(2 * (27 + ROWS * 24) + ROWS * 24 + size_of::<Series>() <= 22 << 10);

impl<'a> Series<'a> {
    pub(super) fn configured(
        file: &'a File,
        codec: block_codec::Format,
        key: [TermId; 2],
    ) -> Option<Box<Self>> {
        static ON: OnceLock<bool> = OnceLock::new();
        ON.get_or_init(|| std::env::var("TL_PACKED_DONOR").as_deref() == Ok("carry"))
            .then(|| Box::new(Self::new(file, codec, key)))
    }

    fn new(file: &'a File, codec: block_codec::Format, key: [TermId; 2]) -> Self {
        Self {
            file,
            codec,
            key,
            lane: [TermId(0); ROWS],
            next: None,
        }
    }

    // Keep a standalone stack buffer out of the path that already owns a
    // continuation. This is also the path for individual frame probes.
    #[inline(never)]
    pub(super) fn single(
        file: &'a File,
        codec: block_codec::Format,
        key: [TermId; 2],
        bytes: &[u8],
        ids: &mut [TermId],
    ) -> io::Result<(bool, usize)> {
        Self::new(file, codec, key).read(0, bytes, ids)
    }

    pub(super) fn matches(
        &self,
        file: &File,
        codec: block_codec::Format,
        key: [TermId; 2],
    ) -> bool {
        std::ptr::eq(file, self.file) && codec == self.codec && key == self.key
    }

    /// Return projection success and bytes omitted during this call. A
    /// mixed second donor can still save the read of a verified first one.
    pub(super) fn read(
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
        visit_projection(self.file, descriptor, n, |frame, count, selected| {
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
        })?;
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
