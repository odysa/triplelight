//! One plan validates both file layouts and owns all packed traversal.
//! The normal spill interface need not understand a join's build index.
pub(super) mod words;
use super::{Encoding, Spill};
use crate::limits::record::{Archive, Frame};
use std::fs::File;
use std::io::{self, BufReader};

/// Lower bound for a build file with distinct input positions. At
/// most 2^(8k-3) ordinals fit a k-byte lane. Every excess record adds
/// another byte to the ordinal and every ID. The payload alone is
/// counted here, before the caller compares to a decoded index.
pub(crate) fn ordinal_minimum(count: u64, width: usize) -> u128 {
    let mut lanes = count as u128;
    for k in 1..8 {
        let more = count.saturating_sub(1u64 << (8 * k - 3));
        if more == 0 {
            break;
        }
        lanes += more as u128;
    }
    lanes.saturating_mul(width as u128 + 1)
}

pub(crate) struct Plan<'a> {
    build: &'a Spill,
    probe: &'a Spill,
    part: usize,
    bytes: u64,
}

impl<'a> Plan<'a> {
    pub(crate) fn measure(
        build: &'a Spill,
        probe: &'a Spill,
        part: usize,
    ) -> io::Result<Option<Self>> {
        if build.encoding == Encoding::Raw
            || build.encoding != probe.encoding
            || build.width != probe.width
        {
            return Ok(None);
        }
        let bytes = std::fs::metadata(build.path(part))?.len();
        // The in-memory length only guides future reservations.
        // Validate the real file before choosing this build layout.
        let (count, expected) = build.extent(part);
        if expected.is_some_and(|n| n != bytes) {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "spill length disagrees with completed writer",
            ));
        }
        let flat = count as u128 * build.width as u128 * 8;
        if bytes as u128 > flat {
            return Ok(None);
        }
        Ok(Some(Self {
            build,
            probe,
            part,
            bytes,
        }))
    }

    pub(crate) fn bytes(&self) -> u64 {
        self.bytes
    }

    fn scan(
        &self,
        run: &Spill,
        buffer: usize,
        check: impl Fn(),
        mut accept: impl FnMut(Frame<'_>) -> io::Result<()>,
    ) -> io::Result<()> {
        let mut file = BufReader::with_capacity(buffer, File::open(run.path(self.part))?);
        let mut raw = vec![0; 8 * (run.width + 1)];
        let rows = run.rows(self.part);
        for i in 0..rows {
            if i.is_multiple_of(4096) {
                check()
            }
            accept(Frame::read(&mut file, &mut raw, i + 1 == rows)?)?;
        }
        Ok(())
    }

    /// Call only after checking the allocation size and taking the full
    /// reservation. A file changed after measurement cannot grow this array.
    pub(crate) fn load(
        &self,
        buffer: usize,
        check: impl Fn(),
        mut accept: impl FnMut(u64, Frame<'_>),
    ) -> io::Result<Archive> {
        let mut archive = Archive::new(self.build.encoding, self.build.width, self.bytes as usize);
        self.scan(self.build, buffer, check, |frame| {
            let offset = archive.append(frame)?;
            accept(offset, frame);
            Ok(())
        })?;
        archive.complete()
    }

    pub(crate) fn visit(
        &self,
        buffer: usize,
        check: impl Fn(),
        mut accept: impl FnMut(Frame<'_>),
    ) -> io::Result<()> {
        self.scan(self.probe, buffer, check, |frame| {
            accept(frame);
            Ok(())
        })
    }
}
