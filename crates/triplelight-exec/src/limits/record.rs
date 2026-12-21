//! Ephemeral spill records. A nonempty file is decoded with the format
//! of its owning run. The query budget opts in before the run is written.
use crate::model::{TermId, id_tag};
use std::io::{self, BufRead};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) enum Encoding {
    Raw,
    Tagged,
    Inline,
}

fn bytes(bits: u64) -> usize {
    (64 - bits.leading_zeros()).div_ceil(8).max(1) as usize
}

fn swap_nibbles(x: u64) -> u64 {
    (x & !255) | u64::from((x as u8).rotate_left(4))
}

impl Encoding {
    fn fold(self, id: TermId) -> u64 {
        if self == Self::Inline && id_tag::of(id) == id_tag::INLINE {
            // Keep length and tag together. The tag still occupies the
            // low nibble, making the inverse choice unambiguous.
            swap_nibbles(id.0.rotate_left(8))
        } else {
            id.0.rotate_left(4)
        }
    }

    fn unfold(self, code: u64) -> TermId {
        if self == Self::Inline && code & 15 == id_tag::INLINE {
            TermId(swap_nibbles(code).rotate_right(8))
        } else {
            TermId(code.rotate_right(4))
        }
    }

    pub(super) fn encode(self, buf: &mut Vec<u8>, seq: u64, row: &[TermId]) -> io::Result<()> {
        buf.clear();
        if self == Self::Raw {
            buf.extend_from_slice(&seq.to_le_bytes());
            for id in row {
                buf.extend_from_slice(&id.0.to_le_bytes());
            }
            return Ok(());
        }
        // Input positions come from an in-memory vector of rows or a
        // slice of at least one full ID per row. Reject any other source
        // that would silently lose ordinal bits in the left shift.
        if seq > u64::MAX >> 3 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "spill ordinal exceeds 61 bits",
            ));
        }
        let head = seq << 3;
        let lane = bytes(row.iter().fold(head, |bits, &id| bits | self.fold(id)));
        let code = head | (lane - 1) as u64;
        buf.extend_from_slice(&code.to_le_bytes()[..lane]);
        for &id in row {
            buf.extend_from_slice(&self.fold(id).to_le_bytes()[..lane]);
        }
        Ok(())
    }

    pub(super) fn decode(
        self,
        file: &mut impl BufRead,
        buf: &mut [u8],
        last: bool,
    ) -> io::Result<(u64, Vec<TermId>)> {
        let mut ids = Vec::with_capacity(buf.len() / 8 - 1);
        let seq = self.decode_into(file, buf, last, &mut ids)?;
        Ok((seq, ids))
    }

    /// The caller owns exactly one row of storage across all its records.
    /// No partially decoded row is delivered to a consumer after failure.
    pub(super) fn decode_into(
        self,
        file: &mut impl BufRead,
        buf: &mut [u8],
        last: bool,
        ids: &mut Vec<TermId>,
    ) -> io::Result<u64> {
        ids.clear();
        if self == Self::Raw {
            file.read_exact(buf)?;
            let mut words = buf
                .as_chunks::<8>()
                .0
                .iter()
                .map(|b| u64::from_le_bytes(*b));
            let seq = words.next().unwrap();
            ids.extend(words.map(TermId));
            return Ok(seq);
        }
        file.read_exact(&mut buf[..1])?;
        let lane = usize::from(buf[0] & 7) + 1;
        let n = (buf.len() / 8) * lane;
        file.read_exact(&mut buf[1..n])?;
        let mut words = buf[..n].chunks_exact(lane).map(|part| {
            let mut bytes = [0; 8];
            bytes[..lane].copy_from_slice(part);
            u64::from_le_bytes(bytes)
        });
        let head = words.next().unwrap();
        let mut occupied = head;
        ids.extend(words.map(|code| {
            occupied |= code;
            self.unfold(code)
        }));
        if bytes(occupied) != lane || last && !file.fill_buf()?.is_empty() {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "invalid packed spill framing",
            ));
        }
        Ok(head >> 3)
    }
}

#[cfg(test)]
mod tests;
