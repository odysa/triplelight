//! RDFSNAP8 value membership and conservative POS pruning.
//!
//! A predicate row [1, p, mask] occupies one entry regardless of degree.
//! For a plain graph an inline literal can occur only as an object, so an
//! existing OSP seek is an exact existence check. A dataset or quoted term
//! can introduce values absent from the default graph. Only those layouts
//! add the stream [2, 1, value] of all distinct inline terms, in value order.
//! Both sections use the existing checksummed block codec.

use crate::disk_index::{DiskIndex, write_index_seekable};
use crate::fixed_sort::FixedSort;
use crate::model::{TermId, id_tag};
use std::fs::OpenOptions;
use std::io::{self, BufWriter, Write};
use std::path::Path;
use triplelight_core::value_id;
use triplelight_rdf::{LiteralRef, NamedNodeRef};

const FILE: &str = "values";
const ZERO: TermId = TermId(0);
const PREDICATES: TermId = TermId(1);
const MEMBERS: [TermId; 2] = [TermId(2), TermId(1)];

/// Unique N-Triples spellings emitted by the builder. A supported value
/// contains no characters requiring escaping. All other terms take the
/// regular checked dictionary path, including alternate RDF spellings.
pub(crate) fn encode_text(text: &[u8]) -> Option<TermId> {
    let body = std::str::from_utf8(text.strip_prefix(b"\"")?.strip_suffix(b">")?).ok()?;
    let (lexical, datatype) = body.split_once("\"^^<")?;
    value_id::try_encode_canonical(LiteralRef::new_typed_literal(
        lexical,
        NamedNodeRef::new_unchecked(datatype),
    ))
}

// Seek to the start of each next tag, never enumerate all values of a predicate.
fn census(pos: &DiskIndex, predicate: TermId) -> io::Result<u16> {
    let mut pos = pos.cursor();
    let mut mask = 0u16;
    let mut start = ZERO;
    while let Some(object) = pos.seek_value(&[predicate], start)? {
        let tag = id_tag::of(object);
        mask |= 1 << tag;
        if tag == 15 {
            break;
        }
        start = TermId((tag + 1) << 60);
    }
    Ok(mask)
}

pub(crate) struct ValueDirectory {
    index: DiskIndex,
    supplemental: bool,
}

impl ValueDirectory {
    pub(crate) fn publish(dir: &Path, extra: Option<FixedSort<8>>) -> io::Result<[u8; 32]> {
        let pos = DiskIndex::<3>::open(dir.join("pos"))?;
        let mut predicates = pos.cursor();
        let mut start = Some(ZERO);
        let masks = std::iter::from_fn(|| {
            let from = start.take()?;
            match predicates.seek_value(&[], from) {
                Ok(Some(p)) => {
                    start = p.0.checked_add(1).map(TermId);
                    Some(census(&pos, p).map(|mask| [PREDICATES, p, TermId(u64::from(mask))]))
                }
                Ok(None) => None,
                Err(e) => Some(Err(e)),
            }
        });
        let membership = extra
            .map(FixedSort::finish_stream)
            .transpose()?
            .into_iter()
            .flatten()
            .map(|entry| {
                let id = TermId(u64::from_be_bytes(entry?));
                Ok([MEMBERS[0], MEMBERS[1], id])
            });
        let path = dir.join(FILE);
        let mut writer = BufWriter::new(
            OpenOptions::new()
                .create_new(true)
                .write(true)
                .open(&path)?,
        );
        write_index_seekable(&mut writer, masks.chain(membership))?;
        writer.flush()?;
        writer.get_ref().sync_all()?;
        Ok(DiskIndex::<3>::open(&path)?.identity())
    }

    pub(crate) fn open(
        dir: &Path,
        identity: &[u8; 32],
        shares: usize,
        supplemental: bool,
    ) -> io::Result<Self> {
        let index = DiskIndex::open_with_share(dir.join(FILE), shares)?;
        if &index.identity() != identity {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "value directory identity mismatch",
            ));
        }
        Ok(Self {
            index,
            supplemental,
        })
    }

    pub(crate) fn contains(&self, id: TermId, osp: &DiskIndex) -> io::Result<bool> {
        if self.supplemental {
            Ok(self.index.seek_value(&MEMBERS, id)? == Some(id))
        } else {
            Ok(osp.seek_value(&[id], ZERO)?.is_some())
        }
    }

    /// In a plain graph the permutation proof establishes OSP membership.
    /// A dataset or quoted term also has an independently routed lookup.
    pub(crate) fn check_reference(&self, id: TermId) -> io::Result<()> {
        if !value_id::valid(id)
            || (self.supplemental && self.index.seek_value(&MEMBERS, id)? != Some(id))
        {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "unknown inline value",
            ));
        }
        Ok(())
    }

    fn read_mask(&self, p: TermId) -> io::Result<u16> {
        let value = self
            .index
            .seek_value(&[PREDICATES, p], ZERO)?
            .unwrap_or(ZERO);
        u16::try_from(value.0)
            .map_err(|_| io::Error::new(io::ErrorKind::InvalidData, "invalid object mask"))
    }

    /// The directory is an optional optimization. An unreadable entry
    /// must leave every tag in play, never exclude a possible match.
    pub(crate) fn mask(&self, p: TermId) -> u16 {
        self.read_mask(p).unwrap_or(u16::MAX)
    }

    pub(crate) fn verify(&self, pos: &DiskIndex) -> io::Result<()> {
        self.index.validate()?;
        let mut start = Some(ZERO);
        let mut cursor = pos.cursor();
        let mut count = 0;
        while let Some(from) = start.take() {
            let Some(p) = cursor.seek_value(&[], from)? else {
                break;
            };
            if self.read_mask(p)? != census(pos, p)? {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidData,
                    "value census disagrees with POS",
                ));
            }
            count += 1;
            start = p.0.checked_add(1).map(TermId);
        }
        let members = if self.supplemental {
            self.index
                .visit_uncached(0..self.index.block_count(), |rows| {
                    if rows
                        .iter()
                        .any(|row| row[..2] == MEMBERS && !value_id::valid(row[2]))
                    {
                        return Err(io::Error::new(
                            io::ErrorKind::InvalidData,
                            "invalid inline member",
                        ));
                    }
                    Ok(())
                })?;
            self.index.cursor().count(&MEMBERS)?
        } else {
            0
        };
        if self.index.cursor().count(&[PREDICATES])? != count || self.index.len() != count + members
        {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "unexpected value directory entries",
            ));
        }
        Ok(())
    }
}
