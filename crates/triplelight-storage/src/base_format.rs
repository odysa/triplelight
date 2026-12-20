//! Definitions of the on-disk base format that its writers (`external_build`, `lazy_dictionary`, `term_block_codec`)
//! and its reader (`disk_snapshot`) share: the limits a stored term must respect, the order sets a base may keep, and
//! the names of its files. A layer below all four, so none of them depends on another for the format's facts (#107).

/// The longest N-Triples term text a base can hold (task #45: the WAL refuses longer terms at commit).
pub(crate) const MAX_TERM: usize = triplelight_core::ntriples::MAX_TOKEN;

// Private scratch shared by construction and verification, never persisted.
// Base dictionary tags 1 through 4 fit in three bits. Removing the intervening
// zero bits preserves equality and lexicographic order for big-endian records.
const TAG_BITS: u32 = 3;
const PAYLOAD_BITS: u32 = u32::BITS - TAG_BITS;
pub(crate) const COMPACT_TERMS: u64 = 1 << PAYLOAD_BITS;
const COMPACT_MASK: u64 = (((1 << TAG_BITS) - 1) << 60) | (COMPACT_TERMS - 1);
pub(crate) fn compact_id(id: u64) -> Option<u32> {
    (id & !COMPACT_MASK == 0).then_some(((id >> 60) << PAYLOAD_BITS) as u32 | id as u32)
}
pub(crate) fn expand_id(packed: u32) -> u64 {
    let packed = u64::from(packed);
    ((packed >> PAYLOAD_BITS) << 60) | (packed & (COMPACT_TERMS - 1))
}

/// Which triple (and quad) orders a base keeps, as bits of their `Perm::ALL` positions (task #73).
pub const ALL_ORDERS: u8 = 0b11_1111;
/// SPO, PSO, POS and OSP: kept by every base. SOP and OPS are served from them when absent (`derived_order`).
pub const REQUIRED_ORDERS: u8 = 0b01_1101;
/// The RDF 1.2 triple-term parts table of an `RDFSNAP7` base.
pub(crate) const TRIPLE_TERMS_FILE: &str = "triple_terms";
/// The files of a triple base: the dictionary, then the six orders in `Perm::ALL` order.
pub(crate) const FILES: [&str; 7] = ["dictionary", "spo", "sop", "pso", "pos", "osp", "ops"];
/// The graph-first quad orders of an `RDFSNAP5`/`RDFSNAP6` base (task #36), in `Perm::ALL` order of their triple part.
pub(crate) const QUAD_FILES: [&str; 6] = ["gspo", "gsop", "gpso", "gpos", "gosp", "gops"];
/// The graph catalog of an `RDFSNAP5` base: every named graph's ID and triple count, empty graphs included.
pub(crate) const CATALOG_FILE: &str = "graphs";
