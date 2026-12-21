//! Short-lived, checksummed frames for sorted 32-bit build keys. Keep a
//! raw page when bases, widths and packed data would be no smaller. The
//! run directory in memory supplies the exact number of remaining rows.
use super::{Packing, bit_width, crc32c, invalid, pack, unpack};
use crate::model::TermId;
use std::io::{self, Read, Write};

pub(crate) const ROWS: usize = 256;
type Key = [u8; 12];
const HEADER: usize = 15; // Three little-endian u32 bases, three widths.

fn encode(rows: &[Key], buffer: &mut Vec<u8>) -> io::Result<()> {
    buffer.clear();
    buffer.resize(HEADER, 0);
    let mut lane = [0u64; ROWS];
    let values = &mut lane[..rows.len()];
    for col in 0..3 {
        let offset = 4 * col;
        for (v, row) in values.iter_mut().zip(rows) {
            *v = u64::from(u32::from_be_bytes(
                row[offset..offset + 4].try_into().unwrap(),
            ));
        }
        let (base, span) = if col == 0 {
            let mut prev = values[0];
            let first = prev;
            let mut span = 0;
            for v in &mut *values {
                let current = *v;
                *v = current
                    .checked_sub(prev)
                    .ok_or_else(|| invalid("unordered run keys"))?;
                prev = current;
                span |= *v;
            }
            (first, span)
        } else {
            let (lo, hi) = values
                .iter()
                .fold((u64::MAX, 0), |(lo, hi), &v| (lo.min(v), hi.max(v)));
            for v in &mut *values {
                *v -= lo;
            }
            (lo, hi - lo)
        };
        let width = bit_width(span);
        buffer[offset..offset + 4].copy_from_slice(&(base as u32).to_le_bytes());
        buffer[12 + col] = width;
        if width != 0 {
            pack(values, usize::from(width), buffer, Packing::Fast);
        }
    }
    Ok(())
}

fn decode(bytes: &[u8], rows: &mut [Key]) -> io::Result<()> {
    if bytes.len() < HEADER {
        return Err(invalid("truncated packed run header"));
    }
    let mut body = &bytes[HEADER..];
    let mut lane = [[TermId(0)]; ROWS];
    let values = &mut lane[..rows.len()];
    for col in 0..3 {
        let offset = 4 * col;
        let base = u32::from_le_bytes(bytes[offset..offset + 4].try_into().unwrap());
        let width = bytes[12 + col];
        if width > 32 {
            return Err(invalid("invalid packed run width"));
        }
        unpack(
            &mut body,
            values,
            0,
            u64::from(base),
            width,
            col == 0,
            Packing::Fast,
        )?;
        if col == 0 && values[0][0].0 != u64::from(base) {
            return Err(invalid("invalid first run delta"));
        }
        for (row, [v]) in rows.iter_mut().zip(&*values) {
            let word = u32::try_from(v.0).map_err(|_| invalid("packed run ID overflow"))?;
            row[offset..offset + 4].copy_from_slice(&word.to_be_bytes());
        }
    }
    if !body.is_empty() {
        return Err(invalid("extra packed run bytes"));
    }
    Ok(())
}

/// A zero length denotes raw bytes. No frame occupies more than the
/// fixed-width image plus its six-byte envelope.
pub(crate) fn write(
    output: &mut impl Write,
    rows: &[Key],
    packed: bool,
    buffer: &mut Vec<u8>,
) -> io::Result<usize> {
    if !(1..=ROWS).contains(&rows.len()) {
        return Err(invalid("invalid run page size"));
    }
    let raw = rows.as_flattened();
    if packed && raw.len() > HEADER {
        encode(rows, buffer)?;
    }
    let (length, body) = if packed && raw.len() > HEADER && buffer.len() < raw.len() {
        (buffer.len() as u16, buffer.as_slice())
    } else {
        (0, raw)
    };
    output.write_all(&length.to_le_bytes())?;
    output.write_all(&crc32c(body).to_le_bytes())?;
    output.write_all(body)?;
    Ok(body.len() + 6)
}

pub(crate) fn read(input: &mut impl Read, rows: &mut [Key]) -> io::Result<()> {
    if !(1..=ROWS).contains(&rows.len()) {
        return Err(invalid("invalid run page size"));
    }
    let mut header = [0; 6];
    input.read_exact(&mut header)?;
    let len = usize::from(u16::from_le_bytes(header[..2].try_into().unwrap()));
    let checksum = u32::from_le_bytes(header[2..].try_into().unwrap());
    if len >= std::mem::size_of_val(rows) {
        return Err(invalid("oversized packed run page"));
    }
    let mut buffer = [0; ROWS * 12];
    let bytes = if len == 0 {
        rows.as_flattened_mut()
    } else {
        &mut buffer[..len]
    };
    input.read_exact(bytes)?;
    if crc32c(bytes) != checksum {
        return Err(invalid("run page checksum mismatch"));
    }
    if len != 0 {
        decode(&buffer[..len], rows)?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_tail_and_width_matches_the_raw_page_including_mixed_tags() {
        let mut scratch = Vec::new();
        let mut encoded = Vec::new();
        let mut decoded = [[0; 12]; ROWS];
        for n in 1..=ROWS {
            for width in 0..=32u32 {
                let hi = ((1u64 << width) - 1) as u32;
                let records: Vec<Key> = (0..n as u32)
                    .map(|i| {
                        let h = if i == 0 { 0 } else { hi };
                        let fields = [h, hi - h, (hi & i) ^ (h >> 1)].map(u32::to_be_bytes);
                        fields.as_flattened().try_into().unwrap()
                    })
                    .collect();
                for packed in [false, true] {
                    encoded.clear();
                    let len = write(&mut encoded, &records, packed, &mut scratch).unwrap();
                    assert_eq!(len, encoded.len());
                    assert!(len <= 6 + 12 * n);
                    read(&mut &encoded[..], &mut decoded[..n]).unwrap();
                    assert_eq!(&decoded[..n], records);
                }
                encode(&records, &mut scratch).unwrap();
                decode(&scratch, &mut decoded[..n]).unwrap();
                assert_eq!(&decoded[..n], records);
            }
        }
    }

    #[test]
    fn corrupt_frames_and_bad_dimensions_fail_closed() {
        let mut buf = Vec::new();
        let mut output = [[0; 12]; 16];
        let mut frame = Vec::new();
        write(&mut frame, &output, true, &mut buf).unwrap();
        for i in 0..frame.len() {
            assert!(read(&mut &frame[..i], &mut output).is_err());
            let mut changed = frame.clone();
            changed[i] ^= 1;
            assert!(read(&mut &changed[..], &mut output).is_err());
        }
        assert!(read(&mut &frame[..], &mut []).is_err());
        assert!(write(&mut frame, &[], true, &mut buf).is_err());
        assert!(write(&mut frame, &[[0; 12]; ROWS + 1], true, &mut buf).is_err());
        assert!(encode(&[[1; 12], [0; 12]], &mut buf).is_err());
        let mut bad = vec![0; HEADER + 1];
        assert!(decode(&bad, &mut output).is_err());
        bad[12] = 33;
        assert!(decode(&bad, &mut output).is_err());
        bad[12] = 1;
        bad[HEADER] = 1;
        assert!(decode(&bad, &mut output[..2]).is_err());
        bad[HEADER] = 2;
        bad[..4].fill(255);
        assert!(decode(&bad, &mut output[..2]).is_err());
    }
}
