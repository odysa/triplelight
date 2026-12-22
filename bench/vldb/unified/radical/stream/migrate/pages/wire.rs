//! Sorted (label, local ordinal) pages. The first label is literal.
//! Remaining adjacent label differences share a width. Ordinal width
//! depends only on the length of this run, including its partial tail.
use super::{invalid, Row};
use std::io::{self, Read, Write};

pub(super) const PAGE: usize = 128;
const HEADER: usize = 17;
const MAX_PAYLOAD: usize = (128 * (PAGE - 1) + 32 * PAGE) / 8;

fn key([p, o]: [u64; 2]) -> u128 {
    (u128::from(p) << 64) | u128::from(o)
}
fn row(label: u128, ordinal: u32) -> Row {
    ([(label >> 64) as u64, label as u64], ordinal)
}
fn width(len: usize) -> usize {
    (usize::BITS - (len - 1).leading_zeros()) as usize
}

struct Fields {
    // A final 16-byte read at the last field must also be in bounds.
    bytes: [u8; MAX_PAYLOAD + 16],
    bit: usize,
}
impl Fields {
    fn new() -> Self {
        Self {
            bytes: [0; MAX_PAYLOAD + 16],
            bit: 0,
        }
    }
    fn put(&mut self, x: u128, bits: usize) {
        if bits > 64 {
            self.put(x as u64 as u128, 64);
            self.put(x >> 64, bits - 64);
            return;
        }
        let at = self.bit / 8;
        let bytes = &mut self.bytes[at..at + 16];
        let value = u128::from(bytes[0]) | (x << (self.bit & 7));
        bytes.copy_from_slice(&value.to_le_bytes());
        self.bit += bits;
    }
    fn take(&mut self, bits: usize) -> u128 {
        if bits > 64 {
            let low = self.take(64);
            return low | (self.take(bits - 64) << 64);
        }
        let at = self.bit / 8;
        let value = u128::from_le_bytes(self.bytes[at..at + 16].try_into().unwrap());
        let out = (value >> (self.bit & 7)) & ((1u128 << bits) - 1);
        self.bit += bits;
        out
    }
}

pub(super) fn write(out: &mut impl Write, rows: &[Row], run: usize) -> io::Result<usize> {
    let largest = rows
        .windows(2)
        .map(|p| key(p[1].0) - key(p[0].0))
        .max()
        .unwrap_or(0);
    let delta = (128 - largest.leading_zeros()) as usize;
    let mut previous = key(rows[0].0);
    let mut fields = Fields::new();
    let ordinal = width(run);
    out.write_all(&previous.to_le_bytes())?;
    out.write_all(&[delta as u8])?;
    for (i, &(label, local)) in rows.iter().enumerate() {
        let next = key(label);
        if i != 0 {
            fields.put(next - previous, delta);
        }
        fields.put(u128::from(local), ordinal);
        previous = next;
    }
    let bytes = fields.bit.div_ceil(8);
    out.write_all(&fields.bytes[..bytes])?;
    Ok(HEADER + bytes)
}

pub(super) fn read(input: &mut impl Read, rows: &mut [Row], run: usize) -> io::Result<()> {
    let mut header = [0; HEADER];
    input.read_exact(&mut header)?;
    let mut label = u128::from_le_bytes(header[..16].try_into().unwrap());
    let delta = header[16] as usize;
    if delta > 128 {
        return Err(invalid());
    }
    let ordinal = width(run);
    let bits = (rows.len() - 1) * delta + rows.len() * ordinal;
    let mut fields = Fields::new();
    input.read_exact(&mut fields.bytes[..bits.div_ceil(8)])?;
    for (i, item) in rows.iter_mut().enumerate() {
        if i > 0 {
            label = label.checked_add(fields.take(delta)).ok_or_else(invalid)?;
        }
        let local = fields.take(ordinal);
        if local >= run as u128 {
            return Err(invalid());
        }
        *item = row(label, local as u32);
    }
    Ok(())
}
