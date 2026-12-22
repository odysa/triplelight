//! The compact buffer holds the temporary prefix followed immediately by the suffix.
use super::{Meter, Source};
use std::{
    fs::File,
    io::{self, ErrorKind, IoSliceMut},
    os::unix::fs::FileExt,
};

pub(in super::super) trait Scalar: Source {
    fn single(&mut self, bytes: &mut [u8], at: u64) -> io::Result<usize>;
}

impl Scalar for &File {
    fn single(&mut self, bytes: &mut [u8], at: u64) -> io::Result<usize> {
        self.read_at(bytes, at)
    }
}

impl Meter {
    fn plain(
        &mut self,
        source: &mut impl Scalar,
        mut at: u64,
        mut target: &mut [u8],
        retained: bool,
        check: &mut impl FnMut() -> io::Result<()>,
    ) -> io::Result<()> {
        while !target.is_empty() {
            check()?;
            self.scalar += 1;
            self.requested += target.len();
            match source.single(target, at) {
                Ok(0) => return Err(ErrorKind::UnexpectedEof.into()),
                Ok(n) if n <= target.len() => {
                    self.transferred += n;
                    self.shorts += usize::from(n < target.len());
                    if retained {
                        self.into_slot += n;
                    }
                    at += n as u64;
                    target = &mut target[n..];
                }
                Ok(_) => return Err(ErrorKind::InvalidData.into()),
                Err(e) if e.kind() == ErrorKind::Interrupted => self.interrupts += 1,
                Err(e) => return Err(e),
            }
        }
        Ok(())
    }

    pub(in super::super) fn compact(
        &mut self,
        source: &mut impl Scalar,
        at: u64,
        temporary: &mut [u8],
        left: usize,
        held: &mut [u8],
        check: &mut impl FnMut() -> io::Result<()>,
    ) -> io::Result<()> {
        let n = temporary
            .len()
            .checked_add(held.len())
            .ok_or(ErrorKind::InvalidInput)?;
        if n == 0
            || left > temporary.len()
            || at
                .checked_add(n as u64)
                .is_none_or(|end| end > i64::MAX as u64)
        {
            return Err(ErrorKind::InvalidInput.into());
        }
        self.groups += 1;
        if held.is_empty() {
            return self.plain(source, at, temporary, false, check);
        }
        if temporary.is_empty() {
            return self.plain(source, at, held, true, check);
        }
        let target = left..left + held.len();
        let (a, b) = temporary.split_at_mut(left);
        if a.is_empty() || b.is_empty() {
            let (first, last) = if a.is_empty() { (held, b) } else { (a, held) };
            let mut table = [IoSliceMut::new(first), IoSliceMut::new(last)];
            self.execute(source, at, &mut table, true, target, check)
        } else {
            let mut table = [
                IoSliceMut::new(a),
                IoSliceMut::new(held),
                IoSliceMut::new(b),
            ];
            self.execute(source, at, &mut table, true, target, check)
        }
    }
}
