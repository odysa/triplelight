//! The last HDT sequence (Z) has one object ID per triple, in SPO order.
//! Its only consumer walks forward. Read and verify the exact packed bytes
//! in bounded chunks instead of holding a second graph-sized array in RAM.
use super::bad;
use crc::{CRC_8_SMBUS, CRC_32_ISCSI, Crc, Digest, Table};
use hdt::containers::vbyte::read_vbyte;
use std::io::{self, BufRead};

const HEADER: Crc<u8> = Crc::<u8>::new(&CRC_8_SMBUS);
const BODY: Crc<u32, Table<16>> = Crc::<u32, Table<16>>::new(&CRC_32_ISCSI);
// A multiple of eight values always ends on a byte boundary for every width.
const CHUNK: usize = 16 * 1024;

pub(super) struct Objects<R> {
    reader: R,
    crc: Digest<'static, u32, Table<16>>,
    bytes: Vec<u8>,
    width: usize,
    mask: usize,
    cursor: usize,
    remaining: usize,
}

impl<R: BufRead> Objects<R> {
    pub(super) fn read(mut reader: R) -> io::Result<Self> {
        let mut prefix = [0; 2];
        reader.read_exact(&mut prefix)?;
        let width = usize::from(prefix[1]);
        if prefix[0] != 1 || width > usize::BITS as usize {
            return Err(bad("expected an HDT Log64 sequence of object IDs"));
        }
        let (remaining, raw) = read_vbyte(&mut reader)?;
        let mut header = HEADER.digest();
        header.update(&prefix);
        header.update(&raw);
        let mut checksum = [0];
        reader.read_exact(&mut checksum)?;
        if header.finalize() != checksum[0] {
            return Err(bad("invalid HDT object header checksum"));
        }
        let mut objects = Self {
            reader,
            crc: BODY.digest(),
            // Tail room for the last unaligned little-endian load. The
            // mask discards all bits outside the current value.
            bytes: vec![0; CHUNK * width / 8 + 16],
            width,
            mask: ((1u128 << width) - 1) as usize,
            cursor: 0,
            remaining,
        };
        objects.refill()?;
        Ok(objects)
    }

    pub(super) fn remaining(&self) -> usize {
        self.remaining
    }

    fn refill(&mut self) -> io::Result<()> {
        let len = (self.remaining.min(CHUNK) * self.width).div_ceil(8);
        let packed = &mut self.bytes[..len];
        self.reader.read_exact(packed)?;
        self.crc.update(packed);
        self.cursor = 0;
        if self.remaining <= CHUNK {
            // Check the trailer before yielding any value of the final
            // chunk so a failed checksum can never publish a manifest.
            let mut checksum = [0; 4];
            self.reader.read_exact(&mut checksum)?;
            if self.crc.clone().finalize() != u32::from_le_bytes(checksum) {
                return Err(bad("invalid HDT object checksum"));
            }
            if !self.reader.fill_buf()?.is_empty() {
                return Err(bad("trailing HDT bytes"));
            }
        }
        Ok(())
    }
}

impl<R: BufRead> Iterator for Objects<R> {
    type Item = io::Result<usize>;

    fn next(&mut self) -> Option<Self::Item> {
        if self.remaining == 0 {
            return None;
        }
        if self.cursor == CHUNK
            && let Err(e) = self.refill()
        {
            self.remaining = 0;
            return Some(Err(e));
        }
        let bit = self.cursor * self.width;
        let start = bit / 8;
        let packed = u128::from_le_bytes(self.bytes[start..start + 16].try_into().unwrap());
        self.cursor += 1;
        self.remaining -= 1;
        Some(Ok((packed >> (bit % 8)) as usize & self.mask))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use hdt::containers::Sequence;

    fn encode(values: &[usize], width: usize) -> Vec<u8> {
        // Sequence::new computes (1 << width) internally. The full
        // machine-word width is already in Sequence's native layout.
        let sequence = if width == usize::BITS as usize {
            Sequence {
                entries: values.len(),
                bits_per_entry: width,
                data: values.to_vec(),
            }
        } else {
            Sequence::new(values)
        };
        assert_eq!(sequence.bits_per_entry, width);
        let mut bytes = Vec::new();
        sequence.write(&mut bytes).unwrap();
        bytes
    }

    #[test]
    fn packed_widths_and_partial_bytes_match_hdt() {
        for width in 0..=usize::BITS as usize {
            let mask = ((1u128 << width) - 1) as usize;
            let mut values: Vec<_> = (0..CHUNK + 3)
                .map(|i| i.wrapping_mul(0x9e37_79b9) & mask)
                .collect();
            values[0] = mask;
            for n in [CHUNK - 1, CHUNK, CHUNK + 3] {
                let bytes = encode(&values[..n], width);
                let original = Sequence::read(&mut bytes.as_slice()).unwrap();
                let mut stream = Objects::read(bytes.as_slice()).unwrap();
                assert_eq!(stream.remaining(), n);
                for (i, &expected) in values[..n].iter().enumerate() {
                    let value = stream.next().unwrap().unwrap();
                    assert_eq!(value, expected, "width {width}, entry {i}");
                    assert_eq!(value, original.get(i));
                }
                assert!(stream.next().is_none());
            }
        }
    }

    #[test]
    fn all_truncations_and_changed_bytes_fail() {
        // Five 3-bit entries leave one padding bit covered by the CRC.
        let bytes = encode(&[1, 2, 3, 4, 5], 3);
        for i in 0..bytes.len() {
            assert!(Objects::read(&bytes[..i]).is_err());
            let mut corrupt = bytes.clone();
            corrupt[i] ^= 0x80;
            assert!(Objects::read(corrupt.as_slice()).is_err(), "byte {i}");
        }
    }

    #[test]
    fn failures_after_first_chunk_stop_iteration() {
        let bytes = encode(&vec![1; CHUNK + 1], 1);
        let mut corrupt = bytes.clone();
        corrupt[6] ^= 1; // a byte already emitted in the first chunk
        let mut extra = bytes.clone();
        extra.push(0);
        for input in [&bytes[..bytes.len() - 5], &corrupt, &extra] {
            let mut stream = Objects::read(input).unwrap();
            for _ in 0..CHUNK {
                assert!(stream.next().unwrap().is_ok());
            }
            assert!(stream.next().unwrap().is_err());
            assert!(stream.next().is_none());
        }
    }
}
