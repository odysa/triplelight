//! The research image is little-endian. A final checksum detects accidental
//! truncation/corruption. Images from untrusted sources are outside this API.
use super::alphabet::Alphabet;
use super::bands::{Moved, StreamKind};
use super::bits::{Fold, SupportRanks};
use super::{quotient, terminals::Layout, Bands, Forest, Quotients, Relation, Terminals};
use crate::contract::Size;
use std::io::{self, Write};

const SINGLETON: &[u8; 8] = b"TLSUCC24";
const COMPOSED: &[u8; 8] = b"TLSUCC23";
const CLIPPED: &[u8; 8] = b"TLSUCC22";
const MULTI: &[u8; 8] = b"TLSUCC21";
const FOLDED: &[u8; 8] = b"TLSUCC20";
const SPARSE: &[u8; 8] = b"TLSUCC19";
const SHIFT: &[u8; 8] = b"TLSUCC18";
const PLANES: &[u8; 8] = b"TLSUCC17";
const LANES: &[u8; 8] = b"TLSUCC16";
const LOCAL: &[u8; 8] = b"TLSUCC15";
const DETACHED: &[u8; 8] = b"TLSUCC14";
const FORKS: &[u8; 8] = b"TLSUCC13";
const PAIRED: &[u8; 8] = b"TLSUCC12";
const OBJECTS: &[u8; 8] = b"TLSUCC11";
const FOREST: &[u8; 8] = b"TLSUCC10";
const CHAIN: &[u8; 8] = b"TLSUCC08";
const PRUNED: &[u8; 8] = b"TLSUCC07";
const INDEXED: &[u8; 8] = b"TLSUCC06";
const SIGNED: &[u8; 8] = b"TLSUCC05";
const LEAVES: &[u8; 8] = b"TLSUCC04";
const MAGIC: &[u8; 8] = b"TLSUCC03";
const SEED: u64 = 0xfead_beef_2734_1001;

pub(super) fn malformed() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, "invalid succinct index")
}

fn update(check: u64, value: u64) -> u64 {
    (check ^ value)
        .rotate_left(13)
        .wrapping_mul(0x9e37_79b9_7f4a_7c15)
}

/// Size categories are charged by the same writer that produces the bytes.
pub(super) struct Encoder<'a> {
    out: Option<&'a mut dyn Write>,
    check: u64,
    pub size: Size,
}

impl<'a> Encoder<'a> {
    pub(super) fn begin(out: Option<&'a mut dyn Write>) -> Self {
        Self {
            out,
            check: SEED,
            size: Size::default(),
        }
    }

    pub(super) fn basic(
        out: &'a mut dyn Write,
        n: usize,
        m: usize,
        shape: StreamKind,
        ranks: SupportRanks,
        fold: Option<Fold>,
    ) -> io::Result<Self> {
        let mut writer = Self::begin(Some(out));
        match shape {
            StreamKind::Singleton => writer.header(&[u64::from_le_bytes(*SINGLETON)])?,
            StreamKind::Composed => writer.header(&[u64::from_le_bytes(*COMPOSED)])?,
            StreamKind::Projected => writer.header(&[u64::from_le_bytes(*FORKS)])?,
            StreamKind::Clipped => writer.header(&[u64::from_le_bytes(*CLIPPED)])?,
            StreamKind::Flat => (),
        }
        writer.dimensions(MAGIC, n, m, ranks, fold)?;
        Ok(writer)
    }

    fn dimensions(
        &mut self,
        kind: &[u8; 8],
        n: usize,
        m: usize,
        ranks: SupportRanks,
        fold: Option<Fold>,
    ) -> io::Result<()> {
        if (fold.is_some() || ranks.mask() != 0) && kind != MAGIC {
            return Err(malformed());
        }
        if let Some(f) = fold {
            let [profile, cuts] = f.header(ranks);
            self.header(&[
                u64::from_le_bytes(if f.multiple() { *MULTI } else { *FOLDED }),
                profile,
                cuts,
                n as u64,
                m as u64,
            ])
        } else if ranks.mask() != 0 {
            self.header(&[
                u64::from_le_bytes(*SPARSE),
                ranks.mask(),
                n as u64,
                m as u64,
            ])
        } else {
            self.header(&[u64::from_le_bytes(*kind), n as u64, m as u64])
        }
    }

    pub(super) fn finish(mut self) -> io::Result<Size> {
        self.header(&[self.check])?;
        Ok(self.size)
    }

    fn words(&mut self, words: &[u64]) -> io::Result<()> {
        if let Some(out) = &mut self.out {
            let mut bytes = [0; 4096];
            for chunk in words.chunks(512) {
                for (slot, &v) in bytes.as_chunks_mut::<8>().0.iter_mut().zip(chunk) {
                    self.check = update(self.check, v);
                    slot.copy_from_slice(&v.to_le_bytes());
                }
                out.write_all(&bytes[..chunk.len() * 8])?;
            }
        }
        Ok(())
    }

    pub fn header(&mut self, words: &[u64]) -> io::Result<()> {
        self.size.framing += 8 * words.len() as u64;
        self.words(words)
    }

    pub fn payload(&mut self, words: &[u64]) -> io::Result<()> {
        self.size.payload += 8 * words.len() as u64;
        self.words(words)
    }

    pub(super) fn replicas(&mut self, words: &[u64]) -> io::Result<()> {
        self.size.replicas += 8 * words.len() as u64;
        self.words(words)
    }

    pub fn directory(&mut self, words: &[u64]) -> io::Result<()> {
        self.size.navigation += 8 * words.len() as u64;
        self.words(words)
    }
}

mod input;
pub(super) use input::Decoder;
#[cfg(test)]
mod streamed;

// Includes the 64 KiB input buffer, bounded field-conversion buffers,
// matrix descriptors, rank-vector metadata, headers and stack allowance.
const OPEN_SLACK: u64 = 1 << 20;

impl<'a> Decoder<'a> {
    pub(super) fn checked(bytes: &'a [u8]) -> io::Result<Self> {
        if bytes.len() < 32 || !bytes.len().is_multiple_of(8) {
            return Err(malformed());
        }
        let (payload, tail) = bytes.split_at(bytes.len() - 8);
        let check = payload
            .as_chunks::<8>()
            .0
            .iter()
            .fold(SEED, |state, v| update(state, u64::from_le_bytes(*v)));
        if tail != check.to_le_bytes() {
            return Err(malformed());
        }
        Ok(Self::Slice(payload))
    }

    #[cfg(any(test, feature = "fiber"))]
    pub(super) fn exhausted(&self) -> bool {
        self.remaining() == 0
    }
}

impl Relation {
    pub(super) fn encode(&self, out: Option<&mut dyn Write>) -> io::Result<Size> {
        let mut writer = Encoder::begin(out);
        if let Some(mode) = self.bands.moved() {
            let tag = match mode {
                Moved::Global => DETACHED,
                Moved::Local => LOCAL,
                Moved::Lanes => LANES,
                Moved::Shift => SHIFT,
                Moved::Planes => PLANES,
            };
            writer.header(&[u64::from_le_bytes(*tag)])?;
        } else if self.bands.is_singleton() {
            writer.header(&[u64::from_le_bytes(*SINGLETON)])?;
        } else if self.bands.is_forked() && self.bands.is_clipped() {
            writer.header(&[u64::from_le_bytes(*COMPOSED)])?;
        } else if self.bands.is_clipped() {
            writer.header(&[u64::from_le_bytes(*CLIPPED)])?;
        } else if self.bands.is_forked() {
            writer.header(&[u64::from_le_bytes(*FORKS)])?;
        } else if self.bands.is_paired() {
            writer.header(&[u64::from_le_bytes(*PAIRED)])?;
        } else if self.bands.is_transposed() {
            writer.header(&[u64::from_le_bytes(*OBJECTS)])?;
        }
        if let Some(map) = &self.quotients {
            map.header(&mut writer)?;
        }
        let cuts = self.band_mask();
        if cuts != 0 {
            writer.header(&[u64::from_le_bytes(*CHAIN), cuts])?;
        }
        writer.dimensions(
            match self.terminals.as_ref().map(Terminals::layout) {
                Some(Layout::Pruned) => PRUNED,
                Some(Layout::Indexed) => INDEXED,
                Some(Layout::Signed) => SIGNED,
                Some(Layout::Dense) => LEAVES,
                None if self.forest.is_some() => FOREST,
                None => MAGIC,
            },
            self.bands.edges(),
            self.bands.axis().ones(),
            SupportRanks::of(&self.subjects, &self.predicates),
            self.predicates.fold(),
        )?;
        for d in &self.domain {
            d.encode(&mut writer)?;
        }
        if let Some(forest) = &self.forest {
            forest.encode(&mut writer)?;
        }
        self.subjects.encode(&mut writer)?;
        self.predicates.encode(&mut writer)?;
        self.bands.encode(&mut writer)?;
        if let Some(leaf) = &self.terminals {
            leaf.encode(&mut writer)?;
        }
        if let Some(map) = &self.quotients {
            map.encode(&mut writer)?;
        }
        writer.finish()
    }

    pub(super) fn decode(bytes: &[u8]) -> io::Result<Self> {
        Self::parse(Decoder::checked(bytes)?, bytes.len())
    }

    /// Read one unsigned flat or projected stream image without a second
    /// copy. The grant covers bulk arrays plus 1 MiB of parser metadata.
    /// Both the exact byte declaration and the physical EOF are checked.
    pub fn open_reader(input: &mut dyn io::Read, bytes: usize, grant: u64) -> io::Result<Self> {
        if usize::BITS != 64
            || bytes < 32
            || !bytes.is_multiple_of(8)
            || bytes > isize::MAX as usize
        {
            return Err(malformed());
        }
        if bytes as u64
            > grant
                .checked_sub(OPEN_SLACK)
                .ok_or(io::ErrorKind::OutOfMemory)?
        {
            return Err(io::ErrorKind::OutOfMemory.into());
        }
        Self::parse(Decoder::stream(input, bytes - 8), bytes).map(Self::configure)
    }

    fn parse(mut reader: Decoder, bytes: usize) -> io::Result<Self> {
        let streamed = reader.streamed();
        let mut magic = reader.word()?.to_le_bytes();
        let objects = &magic == OBJECTS;
        let paired = &magic == PAIRED;
        let singleton = &magic == SINGLETON;
        let composed = singleton || &magic == COMPOSED;
        let forks = composed || &magic == FORKS;
        let clipped = composed || &magic == CLIPPED;
        if streamed && !forks && !clipped && !matches!(&magic, MAGIC | SPARSE | FOLDED | MULTI) {
            return Err(malformed());
        }
        let moved = match &magic {
            LOCAL => Some(Moved::Local),
            DETACHED => Some(Moved::Global),
            LANES => Some(Moved::Lanes),
            SHIFT => Some(Moved::Shift),
            PLANES => Some(Moved::Planes),
            _ => None,
        };
        let detached = moved.is_some();
        if objects || paired || forks || clipped || detached {
            magic = reader.word()?.to_le_bytes();
            if clipped && !matches!(&magic, MAGIC | SPARSE | FOLDED | MULTI) {
                return Err(malformed());
            }
            if !(matches!(&magic, MAGIC | FOREST)
                || ((forks || clipped) && matches!(&magic, SPARSE | FOLDED | MULTI)))
                || (streamed && &magic == FOREST)
            {
                return Err(malformed());
            }
        }
        let mut shift = None;
        if &magic == quotient::MAGIC {
            shift = Some(reader.number()?);
            magic = reader.word()?.to_le_bytes();
        }
        let mut cuts = 0;
        if &magic == CHAIN {
            cuts = reader.word()?;
            if cuts == 0 {
                return Err(malformed());
            }
            magic = reader.word()?.to_le_bytes();
        }
        let mut sparse = 0;
        let mut folded = None;
        let layout = match &magic {
            MAGIC => None,
            FOLDED | MULTI if shift.is_none() && cuts == 0 => {
                folded = Some([reader.word()?, reader.word()?]);
                None
            }
            SPARSE if shift.is_none() && cuts == 0 => {
                sparse = reader.word()?;
                if sparse == 0 {
                    return Err(malformed());
                }
                None
            }
            FOREST if shift.is_none() && cuts == 0 => None,
            LEAVES => Some(Layout::Dense),
            SIGNED => Some(Layout::Signed),
            INDEXED => Some(Layout::Indexed),
            PRUNED => Some(Layout::Pruned),
            _ => return Err(malformed()),
        };
        let n = reader.number()?;
        let m = reader.number()?;
        if (streamed && n > super::O_LIMIT)
            || n > (isize::MAX as usize) / std::mem::size_of::<crate::contract::Triple>()
            || m > n
            || (m == 0) != (n == 0)
            || (!forks && !detached && n > bytes.saturating_mul(8))
        {
            return Err(malformed());
        }
        let domain = [
            Alphabet::decode(&mut reader, m)?,
            Alphabet::decode(
                &mut reader,
                if streamed { m.min(super::P_LIMIT) } else { m },
            )?,
            Alphabet::decode(&mut reader, n)?,
        ];
        let (subjects, predicates, forest) = if &magic == FOREST {
            let (starts, matrix, forest) =
                Forest::decode(&mut reader, domain[0].len(), domain[1].len(), m)?;
            (starts, matrix, Some(forest))
        } else if let Some(meta) = folded {
            let (starts, matrix) = Fold::restore(
                &mut reader,
                m,
                [domain[0].len(), domain[1].len()],
                meta,
                &magic == MULTI,
            )?;
            (starts, matrix, None)
        } else {
            let profile = SupportRanks::checked(sparse, m, domain[1].len())?;
            let (subjects, predicates) =
                profile.restore(&mut reader, m, [domain[0].len(), domain[1].len()])?;
            (subjects, predicates, None)
        };
        let bands = if let Some(mode) = moved {
            Bands::decode_isolated(&mut reader, n, m, domain[2].len(), mode)?
        } else if forks {
            let kind = if singleton {
                StreamKind::Singleton
            } else if composed {
                StreamKind::Composed
            } else {
                StreamKind::Projected
            };
            Bands::decode_tree(&mut reader, n, m, domain[2].len(), kind)?
        } else if clipped {
            Bands::decode_clip(&mut reader, n, m, domain[2].len(), false)?
        } else if paired {
            Bands::decode_pair(&mut reader, n, m, domain[2].len())?
        } else if objects {
            Bands::decode_objects(&mut reader, n, m, domain[2].len())?
        } else {
            Bands::decode(&mut reader, n, m, domain[2].len(), cuts)?
        };
        let terminals = layout
            .map(|layout| Terminals::decode(&mut reader, bytes.saturating_mul(8), layout))
            .transpose()?;
        let quotients = shift
            .map(|s| Quotients::decode(&mut reader, s, domain[0].len(), n))
            .transpose()?;
        reader.complete()?;
        Ok(Self {
            domain,
            subjects,
            predicates,
            bands,
            forest,
            alignment: Default::default(),
            terminals,
            quotients,
        })
    }
}

#[cfg(test)]
mod signed_tests {
    use super::*;

    #[test]
    fn reject_invalid_quotient_shape_padding_and_range() {
        let valid = |shift, words: &[u64]| {
            let data: Vec<_> = words.iter().flat_map(|x| x.to_le_bytes()).collect();
            let mut reader = Decoder::Slice(&data);
            Quotients::decode(&mut reader, shift, 5, 5).is_ok() && reader.remaining() == 0
        };
        assert!(valid(1, &[0b10_01_01_00_00]));
        for invalid in [0, 3, usize::MAX] {
            assert!(!valid(invalid, &[0]));
        }
        assert!(!valid(1, &[]));
        assert!(!valid(1, &[0, 0]));
        assert!(!valid(1, &[3]));
        assert!(!valid(1, &[1 << 10]));
    }

    #[test]
    fn reject_oversized_phase_declarations_before_allocating() {
        for pair in [[64u64, 128], [0, u64::MAX], [0, 0], [2, 127], [1, 128]] {
            let mut bytes = Vec::new();
            bytes.extend(pair[0].to_le_bytes());
            bytes.extend(pair[1].to_le_bytes());
            let mut input = Decoder::Slice(&bytes);
            assert!(Quotients::decode(&mut input, 257, 8191, 128).is_err());
        }
    }

    #[test]
    fn reject_pruned_codes_with_missing_labels_or_inconsistent_degrees() {
        // First row excludes only subject zero. The others are universal.
        let mut words = vec![4u64, 63, 1, 63, 0, 0, 5, (1 << 63) | 1, 0];
        for o in 1..4 {
            words.extend([o, 5, 1 << 63]);
        }
        let first_code = words.len();
        words.extend([0; 8]);
        let valid = |values: &[u64]| {
            let data: Vec<_> = values.iter().flat_map(|v| v.to_le_bytes()).collect();
            let mut input = Decoder::Slice(&data);
            Terminals::decode(&mut input, data.len() * 8, Layout::Pruned).is_ok()
                && input.remaining() == 0
        };
        assert!(!valid(&words));
        words[first_code] = 1;
        assert!(valid(&words));
        words[first_code] = 2;
        assert!(!valid(&words));
        words[first_code] = 1;
        *words.last_mut().unwrap() = 1 << 56;
        assert!(!valid(&words));
    }

    #[test]
    fn reject_directory_lies_even_with_valid_framing() {
        let mut words = vec![4u64, 64, 1, 64, 0];
        for o in 0..4 {
            words.extend([o, 7, 1 << 63]);
        }
        // Four universal rows, one degree-four class, eight code words.
        words.extend([1, 48]);
        words.extend([0; 8]);
        let valid = |words: &[u64]| {
            let data: Vec<_> = words.iter().flat_map(|v| v.to_le_bytes()).collect();
            let mut input = Decoder::Slice(&data);
            Terminals::decode(&mut input, data.len() * 8, Layout::Indexed).is_ok()
                && input.remaining() == 0
        };
        assert!(valid(&words));
        for (index, value) in [
            (17, 0),
            (17, 257),
            (18, 16),
            (18, 49),
            (18, 1 << 16),
            (19, 1),
            (6, 9),
        ] {
            let mut bad = words.clone();
            bad[index] = value;
            assert!(!valid(&bad), "{index} {value}");
        }
        assert!(!valid(&words[..words.len() - 1]));
    }

    #[test]
    fn reject_corrupt_packed_membership_even_with_valid_framing() {
        // One row on local IDs 0..127. Its base, key, tag and payload are
        // explicit here to exercise validation below the outer checksum.
        let read = |tag, word| {
            let values = [1u64, 128, 1, 128, 0, 7, 9, tag, word];
            let data: Vec<_> = values.into_iter().flat_map(u64::to_le_bytes).collect();
            let mut d = Decoder::Slice(&data);
            Terminals::decode(&mut d, data.len() * 8, Layout::Signed).is_ok() && d.remaining() == 0
        };
        assert!(read(2, 1 | (127 << 8)));
        assert!(read((1 << 63) | 2, 1 | (127 << 8)));
        assert!(!read(2, 1 | (1 << 8)));
        assert!(!read(2, 3 | (2 << 8)));
        assert!(!read(2, 1 | (128 << 8)));
        assert!(!read(2, 1 | (3 << 8) | (7 << 16)));
        assert!(!read(9, 0x0807060504030201));
        assert!(!read(u64::MAX, 0));
    }
    #[test]
    fn reject_malformed_local_mask_headers_and_wrong_generation() {
        let mut starts = vec![];
        let mut labels = vec![];
        for row in 0..517u32 {
            starts.push(labels.len());
            if (103..232).contains(&row) {
                labels.extend(0..8);
            }
            labels.push(row + 8);
        }
        let n = labels.len();
        let axis = super::super::Orientation::Local {
            toll: 0,
            guard: false,
        };
        let bands = axis.build(labels, starts, 525, "off");
        assert!(matches!(bands.moved(), Some(Moved::Local)));
        let mut data = vec![];
        bands
            .encode(&mut Encoder {
                out: Some(&mut data),
                check: SEED,
                size: Size::default(),
            })
            .unwrap();
        let valid = |buf: &[u8], local| {
            let mut input = Decoder::Slice(buf);
            Bands::decode_isolated(
                &mut input,
                n,
                517,
                525,
                if local { Moved::Local } else { Moved::Global },
            )
            .is_ok()
                && input.remaining() == 0
        };
        assert!(valid(&data, true));
        assert!(!valid(&data, false));
        let tag = u64::from_le_bytes(data[..8].try_into().unwrap());
        assert_eq!(tag >> 35, 2);
        for (index, value) in [
            (0, tag | (1 << 63)),
            (0, tag & ((1 << 35) - 1)),
            (1, 0),
            (1, u64::MAX),
            (1, (129 << 32) | 500),
            (1, (517 << 32)),
            (2, 130 << 32),
        ] {
            let mut bad = data.clone();
            bad[index * 8..index * 8 + 8].copy_from_slice(&value.to_le_bytes());
            assert!(!valid(&bad, true));
        }
        for i in (0..data.len()).step_by(8) {
            assert!(!valid(&data[..i], true));
        }
    }
    #[test]
    fn packed_lane_keys_and_generation_are_checked_before_navigation() {
        let mut starts = vec![];
        let mut labels = vec![];
        for _ in 0..517 {
            starts.push(labels.len());
            labels.extend(0..3u32);
        }
        let n = labels.len();
        let axis = super::super::Orientation::Lanes {
            toll: 0,
            guard: false,
        };
        let bands = axis.build(labels, starts, 3, "off");
        assert!(matches!(bands.moved(), Some(Moved::Lanes)));
        let mut data = vec![];
        bands
            .encode(&mut Encoder {
                out: Some(&mut data),
                check: SEED,
                size: Size::default(),
            })
            .unwrap();
        let valid = |buf: &[u8], mode| {
            let mut input = Decoder::Slice(buf);
            Bands::decode_isolated(&mut input, n, 517, 3, mode).is_ok() && input.remaining() == 0
        };
        assert!(valid(&data, Moved::Lanes));
        assert!(!valid(&data, Moved::Global));
        assert!(!valid(&data, Moved::Local));
        let tag = u64::from_le_bytes(data[..8].try_into().unwrap());
        let fields = tag & ((1 << 37) - 1);
        assert_eq!(tag >> 37, 3);
        for (index, value) in [
            (0, fields),
            (0, fields | (33 << 37)),
            (0, fields | (2 << 37)),
            (1, 0),
            (1, (3 << 32) | 1),
            (2, u64::MAX),
            (2, 1),
            (2, (1 << 32) | 2),
        ] {
            let mut bad = data.clone();
            bad[index * 8..index * 8 + 8].copy_from_slice(&value.to_le_bytes());
            assert!(!valid(&bad, Moved::Lanes));
        }
        for i in (0..data.len()).step_by(8) {
            assert!(!valid(&data[..i], Moved::Lanes));
        }
    }

    #[test]
    fn shifted_images_reject_rank_and_order_corruption_inside_the_frame() {
        // Three owners, two lanes, four labels. A duplicate and a
        // hole in lane zero cancel at the second breakpoint.
        let tag = 4 | (1 << 33) | (2 << 37);
        let edits = (2 << 32) | 3;
        let words: [u64; 11] = [
            tag,
            1 << 32,
            (3 << 32) | 2,
            edits,
            2 << 32,
            (2 << 32) | 1,
            0b010,
            (1 << 16) | 2,
            3,
            0b101,
            (2 << 16) | 1,
        ];
        let valid = |v: &[u64], mode| {
            let bytes: Vec<_> = v.iter().flat_map(|x| x.to_le_bytes()).collect();
            let mut d = Decoder::Slice(&bytes);
            Bands::decode_isolated(&mut d, 6, 3, 4, mode).is_ok() && d.remaining() == 0
        };
        assert!(valid(&words, Moved::Shift));
        assert!(!valid(&words, Moved::Planes));
        assert!(!valid(&words, Moved::Lanes));
        for i in 0..words.len() {
            assert!(!valid(&words[..i], Moved::Shift));
        }
        for (i, x) in [
            (3, 1),
            (3, u64::MAX),
            (3, 4 << 32 | 3),
            (3, edits + 1),
            (4, 1 << 32),
            (4, 3 << 32),
            (5, 2 << 32),
            (5, 2 << 32 | 3),
            (5, 1 << 32 | 1),
            (6, 0b001),
            (6, 0b100),
            (7, 2 << 16 | 1),
            (8, 4),
            (8, 3 << 32 | 2),
            (8, 0),
        ] {
            let mut v = words;
            v[i] = x;
            assert!(!valid(&v, Moved::Shift), "{i} {x}");
        }
        let mut twice = words[..8].to_vec();
        twice.extend_from_slice(&words[3..8]);
        assert!(!valid(&twice, Moved::Shift));
    }
}
