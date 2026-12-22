//! Consume one ordered tape, including fragmented reads from a FIFO.
use super::invalid;
use crate::contract::Triple;
use std::io::{self, Read};

#[derive(Clone, Copy)]
pub enum Pos {
    /// Tape records are [P,O,S].
    Physical,
    /// Tape records are [S,P,O] sorted by P,O,S.
    Canonical,
}

impl Pos {
    pub(super) fn physical(self, row: Triple) -> Triple {
        match self {
            Self::Physical => row,
            Self::Canonical => [row[1], row[2], row[0]],
        }
    }
}

// Commutative sanity check over distinct physical POS triples. The
// independent native tape digests and relation proof are still required.
fn stamp([p, o, s]: Triple) -> u64 {
    let mut v = p.wrapping_mul(0xbf58_476d_1ce4_e5b9).rotate_left(27) ^ o;
    v = (v ^ (v >> 31))
        .wrapping_mul(0x94d0_49bb_1331_11eb)
        .rotate_left(19)
        ^ s;
    v = (v ^ (v >> 32)).wrapping_mul(0xd6e8_feb8_6659_fd93);
    v ^ (v >> 33)
}

pub(super) struct Audit {
    pub(super) records: u64,
    pub(super) sum: u64,
}

pub(super) const CHUNK: usize = 24 * 16384;

pub(super) fn drain(
    mut tape: impl Read,
    n: usize,
    order: Option<Pos>,
    mut consume: impl FnMut(Triple, usize) -> io::Result<()>,
) -> io::Result<Audit> {
    let mut bytes = vec![0; CHUNK];
    let mut tail = 0;
    let mut previous = None;
    let mut seen = 0;
    let mut audit = Audit { records: 0, sum: 0 };
    loop {
        let count = match tape.read(&mut bytes[tail..]) {
            Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
            other => other?,
        };
        if count == 0 {
            break;
        }
        let total = tail + count;
        let (rows, rest) = bytes[..total].as_chunks::<24>();
        for data in rows {
            audit.records += 1;
            let values: [u64; 3] = std::array::from_fn(|i| {
                u64::from_le_bytes(data[i * 8..i * 8 + 8].try_into().unwrap())
            });
            let row = order.map_or(values, |format| format.physical(values));
            if let Some(last) = previous {
                if row < last {
                    return Err(invalid("input order decreased"));
                }
                if row == last {
                    continue;
                }
            }
            if seen == n {
                return Err(invalid("more distinct triples than declared"));
            }
            let pos = if order.is_some() {
                row
            } else {
                Pos::Canonical.physical(row)
            };
            audit.sum = audit.sum.wrapping_add(stamp(pos));
            consume(row, seen)?;
            seen += 1;
            previous = Some(row);
        }
        tail = rest.len();
        bytes.copy_within(total - tail..total, 0);
    }
    if tail != 0 {
        return Err(invalid("truncated triple"));
    }
    if seen != n {
        return Err(invalid("fewer distinct triples than declared"));
    }
    Ok(audit)
}
