//! Private, seekable construction output. The guarded route enforces
//! a logical length limit at every physical write, including relocation.
use super::exceeded;
use std::{
    fs::File,
    io::{self, Read, Seek, SeekFrom, Write},
};

pub(super) trait Output: Read + Write + Seek {
    fn length(&self) -> io::Result<u64>;
}
impl Output for File {
    fn length(&self) -> io::Result<u64> {
        Ok(self.metadata()?.len())
    }
}

pub(super) struct Bounded<'a> {
    inner: &'a mut File,
    ceiling: u64,
}

impl<'a> Bounded<'a> {
    pub fn new(file: &'a mut File, ceiling: u64) -> Self {
        Self {
            inner: file,
            ceiling,
        }
    }
}
impl Output for Bounded<'_> {
    fn length(&self) -> io::Result<u64> {
        self.inner.length()
    }
}
impl Seek for Bounded<'_> {
    fn seek(&mut self, from: SeekFrom) -> io::Result<u64> {
        self.inner.seek(from)
    }
}
impl Read for Bounded<'_> {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        self.inner.read(buf)
    }
}
impl Write for Bounded<'_> {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        // The caller provides a private, non-appending file. The actual
        // cursor accounts for all seeks and for any prior short writes.
        if !buf.is_empty()
            && self
                .inner
                .stream_position()?
                .checked_add(buf.len() as u64)
                .is_none_or(|end| end > self.ceiling)
        {
            return Err(exceeded("bounded image write exceeds allowed length"));
        }
        self.inner.write(buf)
    }
    fn flush(&mut self) -> io::Result<()> {
        self.inner.flush()
    }
}
