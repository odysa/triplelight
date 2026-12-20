//! Read each front-coded dictionary entry once in ascending HDT ID order.
//! Retain the active section's block offsets, one block and its last value.
use super::{bad, frame, term, wdbench::Variant};
use hdt::containers::{ControlInfo, ControlType, Sequence, vbyte::read_vbyte};
use std::cell::Cell;
use std::io::{self, BufRead};
use triplelight_rdf::Term;

const ROLES: [&str; 4] = ["shared", "subject", "predicate", "object"];

struct Section {
    count: usize,
    block_size: usize,
    offsets: Sequence,
    body: frame::Payload,
    block: Vec<u8>,
    cursor: usize,
    value: Vec<u8>,
    emitted: usize,
}

impl Section {
    fn read(reader: &mut impl BufRead) -> io::Result<Self> {
        let ([kind], [count, length, block_size]) = frame::header::<1, 3>(reader)?;
        if kind != 2 || block_size == 0 || count > u32::MAX as usize {
            return Err(bad("invalid HDT front-coded section"));
        }
        let offsets = Sequence::read(reader).map_err(bad)?;
        // Empty sections may omit the sole sentinel offset.
        if count == 0 && offsets.entries == 0 {
            if length != 0 {
                return Err(bad("nonempty payload for empty HDT section"));
            }
        } else if count.div_ceil(block_size).checked_add(1) != Some(offsets.entries)
            || offsets.get(0) != 0
            || offsets.get(offsets.entries - 1) != length
        {
            return Err(bad("inconsistent HDT dictionary offsets"));
        }
        Ok(Self {
            count,
            block_size,
            offsets,
            body: frame::Payload::new(),
            block: Vec::new(),
            cursor: 0,
            value: Vec::new(),
            emitted: 0,
        })
    }

    fn take(&mut self, reader: &mut impl BufRead) -> io::Result<&str> {
        let first = self.emitted.is_multiple_of(self.block_size);
        if first {
            if self.cursor != self.block.len() {
                return Err(bad("trailing bytes in HDT dictionary block"));
            }
            let i = self.emitted / self.block_size;
            let start = self.offsets.get(i);
            let end = self.offsets.get(i + 1);
            if start >= end || end > self.offsets.get(self.offsets.entries - 1) {
                return Err(bad("non-monotone HDT dictionary offsets"));
            }
            let bytes = end - start;
            self.block
                .try_reserve(bytes.saturating_sub(self.block.len()))
                .map_err(io::Error::other)?;
            self.block.resize(bytes, 0);
            self.body.read(reader, &mut self.block)?;
            self.cursor = 0;
        }
        let mut rest = &self.block[self.cursor..];
        let prefix = if first {
            0
        } else if let [byte @ 128..=255, suffix @ ..] = rest {
            rest = suffix;
            usize::from(byte & 127)
        } else {
            read_vbyte(&mut rest)?.0
        };
        let n = rest
            .iter()
            .position(|&b| b == 0)
            .ok_or_else(|| bad("unterminated HDT dictionary entry"))?;
        if prefix > self.value.len() {
            return Err(bad("invalid HDT dictionary prefix"));
        }
        // The common byte prefix can end in the middle of a UTF-8 code point.
        self.value.truncate(prefix);
        self.value.extend_from_slice(&rest[..n]);
        self.cursor = self.block.len() - rest.len() + n + 1;
        self.emitted += 1;
        std::str::from_utf8(&self.value).map_err(bad)
    }

    fn finish(&self, reader: &mut impl BufRead) -> io::Result<()> {
        if self.cursor != self.block.len() {
            return Err(bad("trailing bytes in HDT dictionary block"));
        }
        self.body.verify(reader)
    }
}

fn check_control(reader: &mut impl BufRead) -> io::Result<()> {
    let control = ControlInfo::read(reader).map_err(bad)?;
    if control.control_type != ControlType::Dictionary
        || control.format != "<http://purl.org/HDT/hdt#dictionaryFour>"
    {
        return Err(bad("expected an HDT four-section dictionary"));
    }
    Ok(())
}

/// Visit all four sections before RDF parsing or any dataset substitutions.
/// For a release comparison, match the HDT field bytes exactly.
pub(super) fn visit_raw(
    reader: &mut impl BufRead,
    expected: [usize; 4],
    mut visit: impl FnMut(&[u8]) -> io::Result<()>,
) -> io::Result<()> {
    check_control(reader)?;
    for count in expected {
        let mut section = Section::read(reader)?;
        if section.count != count {
            return Err(bad("unexpected HDT section size"));
        }
        for _ in 0..count {
            visit(section.take(reader)?.as_bytes())?;
        }
        section.finish(reader)?;
    }
    Ok(())
}

pub(super) fn terms<R: BufRead>(
    mut reader: R,
    tail: &Cell<Option<(R, [usize; 4])>>,
    mut variant: Option<Variant>,
) -> io::Result<impl Iterator<Item = io::Result<Term>>> {
    check_control(&mut reader)?;
    let mut section = Section::read(&mut reader)?;
    let mut source = Some(reader);
    let mut counts = [0; 4];
    let mut role = 0;
    let mut next = move || -> io::Result<Option<Term>> {
        loop {
            let Some(input) = source.as_mut() else {
                return Ok(None);
            };
            if section.emitted < section.count {
                let id = section.emitted + 1;
                let value = section
                    .take(input)
                    .and_then(|s| match &mut variant {
                        Some(v) => v.parse(s, (role == 3).then_some(id)),
                        None => term(s),
                    })
                    .map_err(|e| bad(format!("{} ID {id}: {e}", ROLES[role])))?;
                return Ok(Some(value));
            }
            section
                .finish(input)
                .map_err(|e| bad(format!("{} section: {e}", ROLES[role])))?;
            counts[role] = section.count;
            role += 1;
            if role == counts.len() {
                if let Some(v) = &variant {
                    v.finish(counts)?;
                }
                tail.set(source.take().map(|r| (r, counts)));
                return Ok(None);
            }
            section = Section::read(input)?;
        }
    };
    let mut failed = false;
    Ok(std::iter::from_fn(move || {
        if failed {
            return None;
        }
        let value = next();
        failed = value.is_err();
        value.transpose()
    }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use hdt::{dict_sect_pfc::DictSectPFC, four_sect_dict::FourSectDict};

    fn section(values: &[&str]) -> DictSectPFC {
        DictSectPFC::compress_iter(values.iter().copied(), values.len(), 2)
    }

    fn dictionary(objects: DictSectPFC) -> Vec<u8> {
        let mut bytes = Vec::new();
        FourSectDict {
            shared: section(&[]),
            subjects: section(&["urn:s"]),
            predicates: section(&["urn:p"]),
            objects,
        }
        .write(&mut bytes)
        .unwrap();
        bytes
    }

    #[test]
    fn reconstructs_split_utf8_and_multibyte_prefixes_across_blocks() {
        let prefix = "a".repeat(256);
        let x = format!("urn:{prefix}é");
        let y = format!("urn:{prefix}ê");
        let raw = ["\"é\"@fr-CA", "\"ê\"@fr-CA", &x, &y, "urn:z"];
        let mut bytes = dictionary(section(&raw));
        bytes.extend_from_slice(b"tail");
        let original = FourSectDict::read(&mut bytes.as_slice())
            .unwrap()
            .validate()
            .unwrap();
        let tail = Cell::new(None);
        let mut values = terms(bytes.as_slice(), &tail, None).unwrap();
        assert_eq!(values.next().unwrap().unwrap(), term("urn:s").unwrap());
        assert_eq!(values.next().unwrap().unwrap(), term("urn:p").unwrap());
        for id in 1..=raw.len() {
            let text = original.objects.extract(id).unwrap();
            assert_eq!(text, raw[id - 1]);
            assert_eq!(values.next().unwrap().unwrap(), term(&text).unwrap());
        }
        assert!(tail.take().is_none());
        assert!(values.next().is_none());
        assert_eq!(tail.take(), Some((b"tail".as_slice(), [0, 1, 1, 5])));
        assert!(values.next().is_none());
    }

    #[cfg(target_pointer_width = "64")]
    #[test]
    fn dictionary_block_crossing_four_gib_keeps_high_offset_bits() {
        use hdt::containers::vbyte::encode_vbyte;

        // Encode the header and offset index without allocating the preceding payload.
        let first = u32::MAX as usize - 2;
        let last = first + 6;
        let mut bytes = vec![2];
        for value in [3, last, 2] {
            bytes.extend_from_slice(&encode_vbyte(value));
        }
        bytes.push(crc::Crc::<u8>::new(&crc::CRC_8_SMBUS).checksum(&bytes));
        Sequence::new([0, first, last]).write(&mut bytes).unwrap();
        let mut part = Section::read(&mut bytes.as_slice()).unwrap();
        part.emitted = 2;
        let value = part.take(&mut b"urn:z\0".as_slice()).unwrap();
        assert_eq!(value, "urn:z");
    }

    #[test]
    fn invalid_language_reports_role_and_id_without_lexical_value() {
        let bytes = dictionary(section(&["\"private\"@!"]));
        let tail = Cell::new(None);
        let value = terms(bytes.as_slice(), &tail, None)
            .unwrap()
            .collect::<io::Result<Vec<_>>>();
        let error = value.unwrap_err().to_string();
        assert!(error.contains("object ID 1"));
        assert!(!error.contains("private"));
        assert!(tail.take().is_none());
    }

    #[test]
    fn invalid_sections_with_valid_crcs_never_release_the_triple_reader() {
        let invalid = |part| {
            let data = dictionary(part);
            let tail = Cell::new(None);
            let mut values = terms(data.as_slice(), &tail, None).unwrap();
            assert!(values.by_ref().collect::<io::Result<Vec<_>>>().is_err());
            assert!(values.next().is_none());
            assert!(tail.take().is_none());
        };
        for payload in [
            b"urn:a\0\x86b\0".as_slice(), // prefix longer than previous string
            b"urn:a\0\x04",               // truncated variable-byte integer
            b"urn:a\0\x84b",              // no terminator
            b"urn:a\0\x84\xff\0",         // invalid UTF-8
            b"urn:a\0\x84b\0\0",          // surplus byte
        ] {
            let mut part = section(&["urn:a", "urn:b"]);
            part.packed_data = payload.into();
            part.sequence = Sequence::new([0, payload.len()]);
            invalid(part);
        }
        let mut part = section(&["urn:a"]);
        part.block_size = 0;
        invalid(part);
        for offsets in [vec![0], vec![1, 9, 15], vec![0, 20, 15], vec![0, 0, 15]] {
            let mut part = section(&["urn:a", "urn:b", "urn:c"]);
            part.sequence = Sequence::new(offsets);
            invalid(part);
        }
    }
}
