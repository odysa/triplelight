//! Validated packed records. Comparisons use folded words directly,
//! independent of the byte width chosen for either record.
use super::{Encoding, TermId};
use std::io::{self, BufRead};

fn invalid() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, "invalid packed spill framing")
}

#[derive(Clone, Copy)]
pub(crate) struct Frame<'a> {
    wire: &'a [u8],
    lane: usize,
}

impl<'a> Frame<'a> {
    pub(in crate::limits) fn read(
        file: &mut impl BufRead,
        buf: &'a mut [u8],
        last: bool,
    ) -> io::Result<Frame<'a>> {
        file.read_exact(&mut buf[..1])?;
        let lane = usize::from(buf[0] & 7) + 1;
        let n = (buf.len() / 8) * lane;
        file.read_exact(&mut buf[1..n])?;
        // A canonical width larger than one has a nonzero high byte in
        // some word. The three low framing bits cannot influence this.
        if (lane > 1 && buf[lane - 1..n].iter().step_by(lane).all(|&x| x == 0))
            || (last && !file.fill_buf()?.is_empty())
        {
            return Err(invalid());
        }
        Ok(Frame {
            wire: &buf[..n],
            lane,
        })
    }

    fn slots(self) -> usize {
        self.wire.len() / self.lane - 1
    }

    fn word(self, i: usize) -> u64 {
        let mut bytes = [0; 8];
        let start = i * self.lane;
        bytes[..self.lane].copy_from_slice(&self.wire[start..start + self.lane]);
        u64::from_le_bytes(bytes)
    }

    pub(crate) fn seq(self) -> u64 {
        self.word(0) >> 3
    }
    pub(crate) fn code(self, column: usize) -> u64 {
        self.word(column + 1)
    }

    pub(super) fn codes(self) -> impl Iterator<Item = u64> {
        (0..self.slots()).map(move |i| self.code(i))
    }
}

/// The only offsets stored in the bucket links come from append. Frame
/// boundaries were validated once at ingestion into this private array.
pub(crate) struct Archive {
    encoding: Encoding,
    words: usize,
    expected: usize,
    bytes: Vec<u8>,
}

impl Archive {
    pub(in crate::limits) fn new(encoding: Encoding, width: usize, expected: usize) -> Self {
        Self {
            encoding,
            words: width + 1,
            expected,
            bytes: Vec::with_capacity(expected),
        }
    }

    pub(in crate::limits) fn append(&mut self, frame: Frame<'_>) -> io::Result<u64> {
        let start = self.bytes.len();
        if self.words != frame.slots() + 1 || frame.wire.len() > self.expected - start {
            return Err(invalid());
        }
        self.bytes.extend_from_slice(frame.wire);
        Ok(start as u64)
    }

    pub(in crate::limits) fn complete(self) -> io::Result<Self> {
        if self.bytes.len() != self.expected {
            return Err(invalid());
        }
        Ok(self)
    }

    pub(crate) fn get(&self, offset: u64) -> Frame<'_> {
        let bytes = &self.bytes[offset as usize..];
        let lane = usize::from(bytes[0] & 7) + 1;
        Frame {
            wire: &bytes[..self.words * lane],
            lane,
        }
    }

    /// Zero encodes UNBOUND in both codecs. The plan already checked
    /// that the two files use the same bijection. For compatible pairs
    /// bitwise OR selects the shared or unique term.
    pub(crate) fn merge(&self, left: Frame<'_>, right: Frame<'_>) -> Option<Vec<TermId>> {
        debug_assert_eq!(left.slots(), right.slots());
        if left
            .codes()
            .zip(right.codes())
            .any(|(x, y)| x != 0 && y != 0 && x != y)
        {
            return None;
        }
        let mut row = Vec::with_capacity(left.slots());
        row.extend(
            left.codes()
                .zip(right.codes())
                .map(|(x, y)| self.encoding.unfold(x | y)),
        );
        Some(row)
    }
}
