//! Write scattered POS pages in bounded groups. Error handling keeps
//! the exact uncommitted suffix even if the kernel accepts part of a page.
use nix::{errno::Errno, sys::uio::pwritev};
use std::{
    fs::File,
    io::{self, IoSlice},
    ops::Range,
    os::unix::fs::FileExt,
};

const WIDTH: usize = 64;
pub(super) const SCRATCH: usize = size_of::<[IoSlice<'static>; WIDTH]>();

#[derive(Default)]
struct Stats {
    spans: usize,
    pages: usize,
    segments: usize,
    submissions: usize,
    interrupted: usize,
    partial: usize,
    fallback: usize,
    bytes: usize,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Mode {
    Pages,
    Adjacent,
    Preserve,
}

pub(super) struct Emitter {
    mode: Mode,
    stats: Stats,
}

impl Emitter {
    pub(super) fn configured() -> Option<Self> {
        let mode = match std::env::var("TL_POS_VECTOR").as_deref() {
            Ok("pages") => Mode::Pages,
            Ok("adjacent") => Mode::Adjacent,
            Ok("preserve") => Mode::Preserve,
            _ => return None,
        };
        Some(Self {
            mode,
            stats: Stats::default(),
        })
    }

    pub(super) fn preserve(&self) -> bool {
        self.mode == Mode::Preserve
    }

    pub(super) fn trace(&self) {
        let mode = match self.mode {
            Mode::Pages => "pages",
            Mode::Adjacent => "adjacent",
            Mode::Preserve => "preserve",
        };
        let Stats {
            spans,
            pages,
            segments,
            submissions,
            interrupted,
            partial,
            fallback,
            bytes,
        } = self.stats;
        eprintln!(
            "pos_vector mode={mode} limit={WIDTH} scratch={SCRATCH} spans={spans} pages={pages} segments={segments} submissions={submissions} interrupted={interrupted} partial={partial} fallback={fallback} bytes={bytes}"
        );
    }

    pub(super) fn write(
        &mut self,
        file: &File,
        data: &[u8],
        offset: u64,
        pages: impl Iterator<Item = io::Result<Range<usize>>>,
    ) -> io::Result<()> {
        let mut ranges = pages.peekable();
        let mut views = [IoSlice::new(&[]); WIDTH];
        let mut at = offset;
        self.stats.spans += 1;
        while ranges.peek().is_some() {
            let mut count = 0;
            while count < WIDTH {
                let Some(current) = ranges.next() else { break };
                let mut span = current?;
                self.stats.pages += 1;
                if self.mode != Mode::Pages {
                    while let Some(Ok(next)) = ranges.peek()
                        && span.end == next.start
                    {
                        span.end = next.end;
                        ranges.next();
                        self.stats.pages += 1;
                    }
                }
                views[count] = IoSlice::new(&data[span]);
                count += 1;
            }
            self.stats.segments += count;
            at = self.stats.commit(
                at,
                &mut views[..count],
                |bytes, pos| pwritev(file, bytes, pos).map_err(io::Error::from),
                |bytes, pos| file.write_all_at(bytes, pos),
            )?;
        }
        self.stats.bytes += (at - offset) as usize;
        Ok(())
    }
}

impl Stats {
    fn commit(
        &mut self,
        mut offset: u64,
        mut pending: &mut [IoSlice<'_>],
        mut write: impl FnMut(&[IoSlice<'_>], i64) -> io::Result<usize>,
        mut scalar: impl FnMut(&[u8], u64) -> io::Result<()>,
    ) -> io::Result<u64> {
        let mut remaining: usize = pending.iter().map(|s| s.len()).sum();
        if offset
            .checked_add(remaining as u64)
            .is_none_or(|end| end > i64::MAX as u64)
        {
            return Err(io::ErrorKind::InvalidInput.into());
        }
        while remaining > 0 {
            self.submissions += 1;
            match write(pending, offset as i64) {
                Ok(0) => return Err(io::ErrorKind::WriteZero.into()),
                Ok(n) if n <= remaining => {
                    remaining -= n;
                    self.partial += usize::from(remaining != 0);
                    offset += n as u64;
                    IoSlice::advance_slices(&mut pending, n);
                }
                Ok(_) => return Err(io::ErrorKind::InvalidData.into()),
                Err(e) if e.kind() == io::ErrorKind::Interrupted => self.interrupted += 1,
                Err(e) if unavailable(&e) => {
                    // The prior calls may already have committed a prefix.
                    for piece in pending {
                        self.fallback += 1;
                        scalar(piece, offset)?;
                        offset += piece.len() as u64;
                    }
                    return Ok(offset);
                }
                Err(e) => return Err(e),
            }
        }
        Ok(offset)
    }
}

fn unavailable(error: &io::Error) -> bool {
    error.raw_os_error().is_some_and(|code| {
        [Errno::EINVAL, Errno::ENOSYS, Errno::EOPNOTSUPP]
            .iter()
            .any(|&e| e as i32 == code)
    })
}

#[cfg(test)]
mod tests;
