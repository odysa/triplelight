//! Write scattered POS pages in bounded groups. Error handling keeps
//! the exact uncommitted suffix even if the kernel accepts part of a page.
mod grants;

use nix::{errno::Errno, sys::uio::pwritev};
use std::{
    fs::File,
    io::{self, IoSlice},
    ops::Range,
    os::unix::fs::FileExt,
    time::{Duration, Instant},
};

const WIDTH: usize = 64;
pub(super) const SCRATCH: usize = size_of::<[IoSlice<'static>; WIDTH]>();

#[derive(Default)]
struct Timing {
    issue: Duration,
    emit: Duration,
    longest: usize,
}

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
    timing: Option<Timing>,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Mode {
    Pages,
    Adjacent,
    Preserve,
    First,
    Dyadic,
    Deferred,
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
            Ok("first") => Mode::First,
            Ok("dyadic") => Mode::Dyadic,
            Ok("deferred") => Mode::Deferred,
            _ => return None,
        };
        let timing =
            (std::env::var("TL_POS_VECTOR_TIMING").as_deref() == Ok("1")).then(Timing::default);
        Some(Self {
            mode,
            stats: Stats {
                timing,
                ..Stats::default()
            },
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
            Mode::First => "first",
            Mode::Dyadic => "dyadic",
            Mode::Deferred => "deferred",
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
            ref timing,
        } = self.stats;
        eprintln!(
            "pos_vector mode={mode} limit={WIDTH} scratch={SCRATCH} spans={spans} pages={pages} segments={segments} submissions={submissions} interrupted={interrupted} partial={partial} fallback={fallback} bytes={bytes}"
        );
        if let Some(t) = timing {
            eprintln!(
                "pos_vector_time issue_ns={} emit_ns={} longest={}",
                t.issue.as_nanos(),
                t.emit.as_nanos(),
                t.longest
            );
        }
    }

    pub(super) fn write(
        &mut self,
        file: &File,
        data: &[u8],
        offset: u64,
        pages: impl Iterator<Item = io::Result<Range<usize>>>,
    ) -> io::Result<()> {
        let start = self.stats.timing.as_ref().map(|_| Instant::now());
        let before = self.stats.segments;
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
        if let (Some(time), Some(start)) = (&mut self.stats.timing, start) {
            time.emit += start.elapsed();
            time.longest = time.longest.max(self.stats.segments - before);
        }
        Ok(())
    }
}

impl Stats {
    fn issue<T>(&mut self, submit: impl FnOnce() -> io::Result<T>) -> io::Result<T> {
        let Some(time) = &mut self.timing else {
            return submit();
        };
        let start = Instant::now();
        let result = submit();
        time.issue += start.elapsed();
        result
    }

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
            match self.issue(|| write(pending, offset as i64)) {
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
                        self.issue(|| scalar(piece, offset))?;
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
