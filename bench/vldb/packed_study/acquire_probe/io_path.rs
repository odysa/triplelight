//! One positional group. At most two cuts separate held bytes from temporary bytes.
use nix::{errno::Errno, sys::uio::preadv};
use std::{
    fs::File,
    io::{self, ErrorKind, IoSliceMut},
    ops::Range,
    os::unix::fs::FileExt,
};

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Mode {
    Copy,
    Split,
    Vector,
}

pub(super) trait Source {
    fn submit(&mut self, views: &mut [IoSliceMut<'_>], at: i64) -> io::Result<usize>;
}

impl Source for &File {
    fn submit(&mut self, views: &mut [IoSliceMut<'_>], at: i64) -> io::Result<usize> {
        if views.len() == 1 {
            self.read_at(&mut views[0], at as u64)
        } else {
            preadv(self, views, at).map_err(io::Error::from)
        }
    }
}

#[derive(Default)]
pub(super) struct Meter {
    pub groups: usize,
    pub scalar: usize,
    pub vector: usize,
    pub descriptors: usize,
    pub requested: usize,
    pub transferred: usize,
    pub into_slot: usize,
    pub copied: usize,
    pub shorts: usize,
    pub interrupts: usize,
    pub fallback: usize,
}

fn unsupported(e: &io::Error) -> bool {
    e.kind() == ErrorKind::Unsupported
        || e.raw_os_error()
            .is_some_and(|code| code == Errno::ENOSYS as i32 || code == Errno::EOPNOTSUPP as i32)
}

impl Meter {
    fn execute(
        &mut self,
        io: &mut impl Source,
        at: u64,
        mut pieces: &mut [IoSliceMut<'_>],
        vector: bool,
        dst: Range<usize>,
        check: &mut impl FnMut() -> io::Result<()>,
    ) -> io::Result<()> {
        let mut pos = 0;
        while !pieces.is_empty() {
            check()?;
            let n = if vector && self.fallback == 0 {
                pieces.len()
            } else {
                1
            };
            if n == 1 {
                self.scalar += 1;
            } else {
                self.vector += 1;
                self.descriptors += n;
            }
            let expected: usize = pieces[..n].iter().map(|x| x.len()).sum();
            self.requested += expected;
            match io.submit(&mut pieces[..n], (at + pos as u64) as i64) {
                Ok(0) => return Err(ErrorKind::UnexpectedEof.into()),
                Ok(read) if read <= expected => {
                    self.transferred += read;
                    self.into_slot += (pos + read).min(dst.end).saturating_sub(pos.max(dst.start));
                    self.shorts += usize::from(read < expected);
                    pos += read;
                    IoSliceMut::advance_slices(&mut pieces, read);
                }
                Ok(_) => return Err(ErrorKind::InvalidData.into()),
                Err(e) if e.kind() == ErrorKind::Interrupted => self.interrupts += 1,
                Err(e) if n > 1 && unsupported(&e) => self.fallback += 1,
                Err(e) => return Err(e),
            }
        }
        Ok(())
    }

    pub(super) fn group(
        &mut self,
        io: &mut impl Source,
        at: u64,
        mode: Mode,
        temporary: &mut [u8],
        keep: Range<usize>,
        held: &mut [u8],
        check: &mut impl FnMut() -> io::Result<()>,
    ) -> io::Result<()> {
        if temporary.is_empty()
            || keep.start > keep.end
            || keep.end > temporary.len()
            || keep.len() != held.len()
            || at
                .checked_add(temporary.len() as u64)
                .is_none_or(|end| end > i64::MAX as u64)
        {
            return Err(ErrorKind::InvalidInput.into());
        }
        self.groups += 1;
        if mode == Mode::Copy || keep.is_empty() {
            let mut views = [IoSliceMut::new(temporary)];
            self.execute(io, at, &mut views, false, 0..0, check)?;
            held.copy_from_slice(&temporary[keep]);
            self.copied += held.len();
            return Ok(());
        }
        let (left, rest) = temporary.split_at_mut(keep.start);
        let right = &mut rest[keep.len()..];
        let used = usize::from(left.is_empty())..3 - usize::from(right.is_empty());
        let mut views = [
            IoSliceMut::new(left),
            IoSliceMut::new(held),
            IoSliceMut::new(right),
        ];
        self.execute(io, at, &mut views[used], mode == Mode::Vector, keep, check)
    }
}
