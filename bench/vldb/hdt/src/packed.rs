//! Read HDT adjacency bitmaps and packed IDs together in SPO order.
//! Keep a checked file offset, running CRC and one bounded chunk for
//! each list. All four streams use the original file handle.
use super::{Domains, bad, frame};
use hdt::containers::{ControlInfo, ControlType};
use std::io::{self, BufRead, BufReader, Read, Seek, SeekFrom};

// A multiple of 64 ends on a word boundary at every bit width. The
// bitmap reader relies on the final word fitting in one chunk.
pub(super) const CHUNK: usize = 128 * 1024;

// The two bitmaps delimit objects of one (S,P) pair and predicates of one
// subject. This scan needs only the encoded lists. Building HDT's reverse
// search index would allocate a sort record for each triple.
pub(super) fn edges<R: Read + Seek>(
    mut reader: BufReader<R>,
    domains: Domains,
    expected: Option<usize>,
) -> io::Result<impl Iterator<Item = io::Result<[u32; 3]>>> {
    let control = ControlInfo::read(&mut reader).map_err(bad)?;
    if control.control_type != ControlType::Triples
        || control.format != "<http://purl.org/HDT/hdt#triplesBitmap>"
        || control.get("order").as_deref() != Some("1")
    {
        return Err(bad("expected bitmap triples in SPO order"));
    }
    let mut y = Stream::bitmap(&mut reader)?;
    let mut z = Stream::bitmap(&mut reader)?;
    let mut predicates = Stream::read(&mut reader)?;
    let mut objects = Stream::read(&mut reader)?;
    let end = reader.stream_position()?;
    if end != reader.seek(SeekFrom::End(0))? {
        return Err(bad("truncated or trailing HDT bytes"));
    }
    // Use exact chunk reads. Switching between distant offsets in
    // the dictionary's large read-ahead buffer would discard most of it.
    let mut reader = reader.into_inner();
    let n = objects.remaining;
    let groups = predicates.remaining;
    y.check_len(groups)?;
    z.check_len(n)?;
    if expected.is_some_and(|m| m != n) {
        return Err(bad(format!("expected {expected:?} triples, found {n}")));
    }
    eprintln!("{groups} predicate groups, {n} triples");
    let (mut subject, mut predicate) = (0, 0);
    let mut previous = None;
    Ok((0..n).map(move |i| {
        // HDT predicates are one-based. Read each exactly once at the
        // start of its group, even when a group spans many object chunks.
        if predicate == 0 {
            predicate = predicates.take(&mut reader)?;
        }
        let row = domains.codes(subject, predicate, objects.take(&mut reader)?)?;
        // The translation preserves the order of each HDT role. Require
        // strict SPO order before deduplication can mask a duplicate.
        if previous.replace(row).is_some_and(|prev| prev >= row) {
            return Err(bad("HDT triples not in strict SPO order"));
        }
        if z.bit(&mut reader)? {
            subject += usize::from(y.bit(&mut reader)?);
            predicate = 0;
        }
        // Each closed object group consumes one predicate and one y bit.
        // An early last subject fails the next domain check. A missing
        // boundary or a stray padding bit must fail before the last row.
        if i + 1 == n
            && (predicate != 0
                || predicates.remaining != 0
                || subject != domains.subjects
                || !y.zero_padding()
                || !z.zero_padding())
        {
            return Err(bad("inconsistent HDT adjacency list"));
        }
        Ok(row)
    }))
}

struct Stream {
    offset: u64,
    body: frame::Payload,
    bytes: Vec<u8>,
    width: usize,
    mask: usize,
    cursor: usize,
    remaining: usize,
}

impl Stream {
    /// Validate the header and leave the reader at the next section.
    fn read(reader: &mut (impl BufRead + Seek)) -> io::Result<Self> {
        let ([kind, width], [remaining]) = frame::header::<2, 1>(reader)?;
        let width = usize::from(width);
        if kind != 1 || width > usize::BITS as usize || remaining == 0 {
            return Err(bad("expected a nonempty HDT Log64 sequence"));
        }
        Self::open(reader, width, remaining)
    }

    fn bitmap(reader: &mut (impl BufRead + Seek)) -> io::Result<Self> {
        let ([kind], [count]) = frame::header::<1, 1>(reader)?;
        if kind != 1 || count == 0 {
            return Err(bad("expected a nonempty HDT bitmap"));
        }
        Self::open(reader, 1, count)
    }

    fn open(reader: &mut impl Seek, width: usize, remaining: usize) -> io::Result<Self> {
        let offset = reader.stream_position()?;
        let end = (remaining as u64)
            .checked_mul(width as u64)
            .and_then(|bits| offset.checked_add(bits.div_ceil(8)))
            .and_then(|end| end.checked_add(4)) // CRC32C trailer
            .ok_or_else(|| bad("HDT sequence extent overflow"))?;
        reader.seek(SeekFrom::Start(end))?;
        Ok(Self {
            offset,
            body: frame::Payload::new(),
            // Tail room for the last unaligned little-endian load. The
            // mask discards all bits outside the current value.
            bytes: vec![0; (remaining.min(CHUNK) * width).div_ceil(8) + 16],
            width,
            mask: ((1u128 << width) - 1) as usize,
            cursor: CHUNK,
            remaining,
        })
    }

    fn check_len(&self, n: usize) -> io::Result<()> {
        // Some writers round bitmap lengths up to whole words.
        if self.remaining < n
            || n.checked_next_multiple_of(64)
                .is_none_or(|end| self.remaining > end)
        {
            return Err(bad("invalid HDT bitmap length"));
        }
        Ok(())
    }

    /// Check all remaining bits including those outside the declared bit
    /// length in the last byte. Chunks end on whole words, so the complete
    /// padding always belongs to the final chunk.
    fn zero_padding(&self) -> bool {
        self.remaining < 64
            && self.cursor + self.remaining <= CHUNK
            && (self.cursor..(self.cursor + self.remaining).next_multiple_of(8))
                .all(|i| self.bytes[i / 8] & (1 << (i % 8)) == 0)
    }

    fn refill(&mut self, reader: &mut (impl Read + Seek)) -> io::Result<()> {
        let len = (self.remaining.min(CHUNK) * self.width).div_ceil(8);
        reader.seek(SeekFrom::Start(self.offset))?;
        self.body.read(reader, &mut self.bytes[..len])?;
        self.offset += len as u64;
        self.cursor = 0;
        if self.remaining <= CHUNK {
            // Check the trailer before yielding any value of the final
            // chunk so a failed checksum can never publish a manifest.
            self.body.verify(reader)?;
        }
        Ok(())
    }

    fn advance(&mut self, reader: &mut (impl Read + Seek)) -> io::Result<usize> {
        if self.remaining == 0 {
            return Err(bad("exhausted HDT sequence"));
        }
        if self.cursor == CHUNK
            && let Err(e) = self.refill(reader)
        {
            self.remaining = 0;
            return Err(e);
        }
        let index = self.cursor;
        self.cursor += 1;
        self.remaining -= 1;
        Ok(index)
    }

    fn bit(&mut self, reader: &mut (impl Read + Seek)) -> io::Result<bool> {
        let bit = self.advance(reader)?;
        Ok(self.bytes[bit / 8] & (1 << (bit % 8)) != 0)
    }

    fn take(&mut self, reader: &mut (impl Read + Seek)) -> io::Result<usize> {
        let bit = self.advance(reader)? * self.width;
        let start = bit / 8;
        let offset = bit % 8;
        // Up to seven low bits can belong to the previous ID. A 57-bit
        // value still fits one unaligned word at every starting offset.
        let packed = if self.width <= 57 {
            u64::from_le_bytes(self.bytes[start..start + 8].try_into().unwrap()) >> offset
        } else {
            (u128::from_le_bytes(self.bytes[start..start + 16].try_into().unwrap()) >> offset)
                as u64
        };
        Ok(packed as usize & self.mask)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use hdt::containers::Sequence;

    fn bitmap(len: usize, bits: u64) -> Vec<u8> {
        let mut bytes = vec![1];
        bytes.extend_from_slice(&hdt::containers::vbyte::encode_vbyte(len));
        bytes.push(crc::Crc::<u8>::new(&crc::CRC_8_SMBUS).checksum(&bytes));
        let mut body = bits.to_le_bytes().to_vec();
        body.resize(len.div_ceil(8), 0);
        bytes.extend_from_slice(&body);
        bytes.extend_from_slice(
            &crc::Crc::<u32>::new(&crc::CRC_32_ISCSI)
                .checksum(&body)
                .to_le_bytes(),
        );
        bytes
    }

    #[test]
    fn bitmap_counts_and_padding_cannot_substitute_for_list_ends() {
        let read = |y, z| -> io::Result<Vec<_>> {
            let mut bytes = Vec::new();
            ControlInfo::bitmap_triples(1, 4).write(&mut bytes).unwrap();
            bytes.extend(y);
            bytes.extend(z);
            Sequence::new([1, 2, 1]).write(&mut bytes).unwrap();
            Sequence::new([1, 2, 1, 2]).write(&mut bytes).unwrap();
            let source = BufReader::new(io::Cursor::new(bytes));
            edges(source, Domains::from_sections([0, 2, 2, 2])?, Some(4))?.collect()
        };
        let expected = [[0, 2, 4], [0, 2, 5], [0, 3, 4], [1, 2, 5]];
        for (m, n) in [(3, 4), (64, 64)] {
            assert_eq!(read(bitmap(m, 6), bitmap(n, 14)).unwrap(), expected);
            for y in [0b010, 0b111, 0b1010, 0b10000110] {
                assert!(read(bitmap(m, y), bitmap(n, 14)).is_err());
            }
            for z in [0b0110, 0b1010, 0b1111, 0b10110, 0b10001110] {
                assert!(read(bitmap(m, 6), bitmap(n, z)).is_err());
            }
        }
        for len in [0, 2, 65] {
            assert!(read(bitmap(len, 6), bitmap(4, 14)).is_err());
            assert!(read(bitmap(3, 6), bitmap(len, 14)).is_err());
        }
    }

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
                let mut reader = io::Cursor::new(bytes.as_slice());
                let mut stream = Stream::read(&mut reader).unwrap();
                assert_eq!(reader.position(), bytes.len() as u64);
                assert_eq!(stream.remaining, n);
                for (i, &expected) in values[..n].iter().enumerate() {
                    let value = stream.take(&mut reader).unwrap();
                    assert_eq!(value, expected, "width {width}, entry {i}");
                    assert_eq!(value, original.get(i));
                }
                assert_eq!(stream.remaining, 0);
            }
        }
    }

    #[test]
    fn all_truncations_and_changed_bytes_fail() {
        // Five 3-bit entries leave one padding bit covered by the CRC.
        let bytes = encode(&[1, 2, 3, 4, 5], 3);
        let decode = |bytes: &[u8]| -> io::Result<()> {
            let mut reader = io::Cursor::new(bytes);
            let mut stream = Stream::read(&mut reader)?;
            while stream.remaining != 0 {
                stream.take(&mut reader)?;
            }
            Ok(())
        };
        for i in 0..bytes.len() {
            assert!(decode(&bytes[..i]).is_err());
            let mut corrupt = bytes.clone();
            corrupt[i] ^= 0x80;
            assert!(decode(corrupt.as_slice()).is_err(), "byte {i}");
        }
    }

    #[test]
    #[cfg(target_pointer_width = "64")]
    fn oversized_extent_fails_before_seeking_or_allocating_for_the_count() {
        let mut bytes = vec![1, 64];
        bytes.extend_from_slice(&hdt::containers::vbyte::encode_vbyte(usize::MAX));
        bytes.push(crc::Crc::<u8>::new(&crc::CRC_8_SMBUS).checksum(&bytes));
        let mut input = io::Cursor::new(bytes);
        assert!(Stream::read(&mut input).is_err());
        assert_eq!(input.position(), input.get_ref().len() as u64);
    }

    #[test]
    fn failures_after_first_chunk_stop_iteration() {
        let bytes = encode(&vec![1; CHUNK + 1], 1);
        let mut corrupt = bytes.clone();
        corrupt[6] ^= 1; // a byte already emitted in the first chunk
        for input in [&bytes[..bytes.len() - 5], &corrupt] {
            let mut reader = io::Cursor::new(input);
            let mut stream = Stream::read(&mut reader).unwrap();
            for _ in 0..CHUNK {
                assert!(stream.take(&mut reader).is_ok());
            }
            assert!(stream.take(&mut reader).is_err());
            assert_eq!(stream.remaining, 0);
        }
    }
}
