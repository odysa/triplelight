//! `RDFSNAP8` (next-gen N1, #183; layout frozen in #182's STAGE1_PROTOCOL `7736dcad`, byte order checked against it
//! 12-02): the store format that carries typed IDs (L1) and per-column codecs (L2). Protocol duties outside this
//! header, for integration: stage-1 bases always set bit 0; on open, `RDFSNAP8` and CURRENT's `typedid-1 ` fence
//! must agree (Alex's side); the reader must not reinterpret `RDFSNAP7`'s RDF 1.2 meaning; refusal happens before WAL
//! replay or any file is changed.
//!
//! After the magic, three bytes, then the identities exactly as `RDFSNAP6`/`RDFSNAP7`:
//! - kept orders (bit i = `Perm::ALL[i]`, at least `REQUIRED_ORDERS`), as `RDFSNAP6`;
//! - required features: bit 0 typed IDs, bit 1 named graphs, bit 2 RDF 1.2 parts table; every other bit reserved.
//!   A reader that does not know a set bit refuses the base before anything else (WAL replay included) is read;
//! - `min_index_reader`: the highest index-file generation any index file of the base needs (`RDFIDX06` = 6, L2's
//!   per-column codecs `RDFIDX07` = 7). A reader supporting less refuses the base. Index files keep their own magic;
//!   compaction that writes a newer generation raises this byte in the same manifest publish, so stores migrate once.
//!
//! To integrate (on the gate G base, after #170's move to `disk_snapshot/`): `DiskSnapshot::open` matches
//! `b"RDFSNAP8" => 8`, calls `Header8::read` instead of the `RDFSNAP6` flags read, and takes `orders`,
//! `named_graphs = features & NAMED != 0`, `rdf12 = features & RDF12 != 0` from it; identities follow unchanged.
//! `kept_orders` learns `RDFSNAP8`. The writer (`external_build`) emits `RDFSNAP8` only when the base holds typed IDs
//! or generation-7 index files; every other base stays `RDFSNAP4`-`RDFSNAP7`, byte-identical to today.
use std::io::{self, Read, Write};

pub(crate) const MAGIC8: &[u8; 8] = b"RDFSNAP8";
pub(crate) const TYPED_IDS: u8 = 1 << 0;
pub(crate) const NAMED_GRAPHS: u8 = 1 << 1;
pub(crate) const RDF12: u8 = 1 << 2;
/// The feature bits this build understands. RDF 1.2 bases need the `rdf-12` feature, as `RDFSNAP7` does.
pub(crate) const KNOWN_FEATURES: u8 = TYPED_IDS | NAMED_GRAPHS | if cfg!(feature = "rdf-12") { RDF12 } else { 0 };
/// The newest index-file generation this build reads (`RDFIDX06`). Raised to 7 when L2's codecs land.
pub(crate) const INDEX_GENERATION: u8 = 6;
/// The oldest generation a v8 base may name: v8 never holds pre-v6 index files.
const OLDEST_GENERATION: u8 = 6;

/// The three bytes after `RDFSNAP8`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct Header8 { pub orders: u8, pub features: u8, pub min_index_reader: u8 }

fn unsupported(msg: &'static str) -> io::Error { io::Error::new(io::ErrorKind::Unsupported, msg) }
fn bad(msg: &'static str) -> io::Error { io::Error::new(io::ErrorKind::InvalidData, msg) }

impl Header8 {
    /// Reads and checks the header (the magic already consumed). Refusals for a newer writer are `Unsupported`, so a
    /// caller can tell "upgrade the binary" from "damaged file" (`InvalidData`).
    pub(crate) fn read(r: &mut impl Read, all_orders: u8, required_orders: u8) -> io::Result<Self> {
        let mut b = [0u8; 3];
        r.read_exact(&mut b)?;
        let h = Header8 { orders: b[0], features: b[1], min_index_reader: b[2] };
        if h.features & !(TYPED_IDS | NAMED_GRAPHS | RDF12) != 0 {
            return Err(unsupported("this store needs a feature this build does not know: upgrade the binary"));
        }
        if h.features & RDF12 != 0 && KNOWN_FEATURES & RDF12 == 0 {
            return Err(unsupported("this store holds RDF 1.2 terms; open it with a build that has the rdf-12 feature"));
        }
        if h.min_index_reader > INDEX_GENERATION {
            return Err(unsupported("this store's index files need a newer index reader: upgrade the binary"));
        }
        if h.min_index_reader < OLDEST_GENERATION { return Err(bad("bad RDFSNAP8 index generation")) }
        if h.orders & !all_orders != 0 || h.orders & required_orders != required_orders {
            return Err(bad("bad RDFSNAP8 order set"));
        }
        Ok(h)
    }

    /// Writes the magic and the header.
    pub(crate) fn write(&self, w: &mut impl Write) -> io::Result<()> {
        debug_assert!(self.features & !KNOWN_FEATURES == 0 && (OLDEST_GENERATION..=INDEX_GENERATION).contains(&self.min_index_reader));
        w.write_all(MAGIC8)?;
        w.write_all(&[self.orders, self.features, self.min_index_reader])
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    const ALL: u8 = 0b11_1111;
    const REQ: u8 = 0b01_1101;

    fn parse(bytes: &[u8]) -> io::Result<Header8> {
        assert_eq!(&bytes[..8], MAGIC8);
        Header8::read(&mut &bytes[8..], ALL, REQ)
    }

    #[test]
    fn header_round_trips() {
        for (orders, features) in [(ALL, TYPED_IDS), (REQ, TYPED_IDS), (REQ, TYPED_IDS | NAMED_GRAPHS), (ALL, 0)] {
            let h = Header8 { orders, features, min_index_reader: 6 };
            let mut out = Vec::new();
            h.write(&mut out).unwrap();
            assert_eq!(out.len(), 11);
            assert_eq!(parse(&out).unwrap(), h);
        }
    }

    /// A newer writer's base is refused as `Unsupported` (upgrade), a damaged one as `InvalidData`, before any
    /// identity, index file or WAL is read.
    #[test]
    fn unknown_features_and_newer_generations_are_refused() {
        let with = |o: u8, f: u8, g: u8| { let mut v = MAGIC8.to_vec(); v.extend([o, f, g]); v };
        for f in [1u8 << 3, 1 << 7, 0xf8] {
            assert_eq!(parse(&with(ALL, f, 6)).unwrap_err().kind(), io::ErrorKind::Unsupported, "feature {f:#x}");
        }
        assert_eq!(parse(&with(ALL, TYPED_IDS, INDEX_GENERATION + 1)).unwrap_err().kind(), io::ErrorKind::Unsupported);
        assert_eq!(parse(&with(ALL, TYPED_IDS, 5)).unwrap_err().kind(), io::ErrorKind::InvalidData);
        assert_eq!(parse(&with(0b00_0001, TYPED_IDS, 6)).unwrap_err().kind(), io::ErrorKind::InvalidData, "missing required orders");
        assert_eq!(parse(&with(0b1101_1101, TYPED_IDS, 6)).unwrap_err().kind(), io::ErrorKind::InvalidData, "unknown order bit");
        assert!(parse(&with(ALL, TYPED_IDS, 6)[..10]).is_err(), "truncated");
        if !cfg!(feature = "rdf-12") {
            assert_eq!(parse(&with(ALL, RDF12, 6)).unwrap_err().kind(), io::ErrorKind::Unsupported);
        }
    }
}
