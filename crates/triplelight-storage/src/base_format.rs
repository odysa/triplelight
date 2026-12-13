//! Definitions of the on-disk base format that its writers (`external_build`, `lazy_dictionary`, `term_block_codec`)
//! and its reader (`disk_snapshot`) share: the limits a stored term must respect, the order sets a base may keep, and
//! the names of its files. A layer below all four, so none of them depends on another for the format's facts (#107).

/// The longest N-Triples term text a base can hold (task #45: the WAL refuses longer terms at commit).
pub(crate) const MAX_TERM: usize = triplelight_core::ntriples::MAX_TOKEN;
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

pub(crate) mod stats_file {
    //! The generation-7 `stats` file of a base (#192, the planner owner's L5 contract `GEN7_STATS_SECTION.md`): planner statistics
    //! computed once at build time so a server need not rescan the base at every start. Storage owns only the envelope;
    //! the payload is the planner's `Stats::encode()` bytes (`TLSTATS2`), opaque here.
    //!
    //! Layout: `TLSTG701` magic, the SHA-256 of the base manifest's core prefix (binds the statistics to this base's
    //! dictionary and index identities without a manifest <-> stats hash cycle), the payload length (`u64` LE), the
    //! payload's CRC-32C (`u32` LE), then the payload, nothing after it. The manifest's trailer records the whole file's
    //! length and SHA-256. Statistics are optional: any check that fails means "no persisted statistics" and the caller
    //! scans, never an open error.
    use sha2::{Digest, Sha256};
    use std::io::{self, Write};
    use std::path::Path;

    /// File name of a base's persisted planner statistics.
    pub(crate) const STATS_FILE: &str = "stats";
    pub(crate) const MAGIC: &[u8; 8] = b"TLSTG701";
    const HEADER: usize = 8 + 32 + 8 + 4;
    /// The largest payload ever written or read (the planner owner's bound; the loader also caps it by the Resident budget).
    pub(crate) const MAX_FILE: u64 = 64 << 20;

    /// The manifest trailer's record of a written `stats` file.
    #[derive(Clone, Copy, Debug, PartialEq, Eq)]
    pub(crate) struct Written { pub(crate) len: u64, pub(crate) sha256: [u8; 32] }

    /// Writes `dir/stats` for a base whose manifest core prefix hashes to `core`, and syncs it. `None` (nothing
    /// written, trailer `present = 0`) when the payload is empty or over the bound.
    pub(crate) fn write(dir: &Path, core: [u8; 32], payload: &[u8]) -> io::Result<Option<Written>> {
        if payload.is_empty() || (HEADER + payload.len()) as u64 > MAX_FILE { return Ok(None) }
        let mut bytes = Vec::with_capacity(HEADER + payload.len());
        bytes.extend_from_slice(MAGIC);
        bytes.extend_from_slice(&core);
        bytes.extend_from_slice(&(payload.len() as u64).to_le_bytes());
        bytes.extend_from_slice(&crate::block_codec::crc32c::crc32c(payload).to_le_bytes());
        bytes.extend_from_slice(payload);
        let path = dir.join(STATS_FILE);
        let mut f = std::fs::File::create(&path)?;
        f.write_all(&bytes)?;
        f.sync_all()?;
        Ok(Some(Written { len: bytes.len() as u64, sha256: Sha256::digest(&bytes).into() }))
    }

    /// The verified payload of `dir/stats`, or `None` when the trailer says absent or any check fails: the file's length
    /// and SHA-256 against the trailer, magic, core identity, payload length (also against `cap`) and CRC-32C.
    pub(crate) fn read(dir: &Path, trailer: Option<Written>, core: [u8; 32], cap: u64) -> Option<Vec<u8>> {
        let w = trailer?;
        if w.len > MAX_FILE.min(cap) || w.len < HEADER as u64 { return None }
        let bytes = std::fs::read(dir.join(STATS_FILE)).ok()?;
        if bytes.len() as u64 != w.len || Sha256::digest(&bytes).as_slice() != w.sha256 { return None }
        if &bytes[..8] != MAGIC || bytes[8..40] != core { return None }
        let len = u64::from_le_bytes(bytes[40..48].try_into().unwrap());
        let crc = u32::from_le_bytes(bytes[48..52].try_into().unwrap());
        let payload = &bytes[HEADER..];
        if len != payload.len() as u64 || crate::block_codec::crc32c::crc32c(payload) != crc { return None }
        Some(payload.to_vec())
    }

    #[cfg(test)]
    mod tests {
        use super::*;
        #[test]
        fn a_stats_file_reads_back_only_when_every_check_holds() {
            let dir = std::env::temp_dir().join(format!("tl-stats-{}", std::process::id()));
            std::fs::create_dir_all(&dir).unwrap();
            let (core, payload) = ([7u8; 32], b"TLSTATS2 payload bytes".to_vec());
            let w = write(&dir, core, &payload).unwrap().unwrap();
            assert_eq!(read(&dir, Some(w), core, MAX_FILE).as_deref(), Some(&payload[..]));
            assert_eq!(read(&dir, None, core, MAX_FILE), None, "absent in the trailer");
            assert_eq!(read(&dir, Some(w), [8u8; 32], MAX_FILE), None, "another base's statistics");
            assert_eq!(read(&dir, Some(Written { len: w.len + 1, ..w }), core, MAX_FILE), None, "length");
            assert_eq!(read(&dir, Some(Written { sha256: [0; 32], ..w }), core, MAX_FILE), None, "checksum");
            assert_eq!(read(&dir, Some(w), core, w.len - 1), None, "over the memory cap");
            let path = dir.join(super::STATS_FILE);
            let mut bytes = std::fs::read(&path).unwrap();
            *bytes.last_mut().unwrap() ^= 1;
            std::fs::write(&path, &bytes).unwrap();
            let w2 = Written { len: bytes.len() as u64, sha256: Sha256::digest(&bytes).into() };
            assert_eq!(read(&dir, Some(w2), core, MAX_FILE), None, "payload CRC");
            assert_eq!(write(&dir, core, &[]).unwrap(), None, "empty payload writes nothing");
            std::fs::remove_dir_all(&dir).unwrap();
        }
    }
}

pub(crate) mod seal_file {
    //! The `dictionary.seal` file of an `RDFSNAP9` base (#177; #167's per-term guard moved to publication, audit
    //! d7b22f80): the record that every block of this exact dictionary passed the full per-term check before the base
    //! was published. Unlike statistics it is mandatory: an `RDFSNAP9` base whose seal is missing or does not match
    //! fails to open.
    //!
    //! Layout (88 bytes): `TLSEAL01` magic, verifier version (`u32` LE), scope (`u32` LE), block count (`u64` LE), the
    //! dictionary identity (SHA-256 of its directory), and the SHA-256 of the manifest's core prefix (binds the seal to
    //! this base, so a seal copied from another base with an identical dictionary is still refused). The manifest's
    //! trailer records the file's length and SHA-256.
    use sha2::{Digest, Sha256};
    use std::io::{self, Write};
    use std::path::Path;

    pub(crate) const SEAL_FILE: &str = "dictionary.seal";
    pub(crate) const MAGIC: &[u8; 8] = b"TLSEAL01";
    pub(crate) const LEN: usize = 8 + 4 + 4 + 8 + 32 + 32;

    /// What a seal certifies.
    #[derive(Clone, Copy, Debug, PartialEq, Eq)]
    pub(crate) struct Seal { pub(crate) version: u32, pub(crate) scope: u32, pub(crate) blocks: u64, pub(crate) dictionary: [u8; 32], pub(crate) core: [u8; 32] }
    /// The manifest trailer's record of a written seal file.
    #[derive(Clone, Copy, Debug, PartialEq, Eq)]
    pub(crate) struct Written { pub(crate) len: u64, pub(crate) sha256: [u8; 32] }

    fn bytes_of(seal: &Seal) -> Vec<u8> {
        let mut b = Vec::with_capacity(LEN);
        b.extend_from_slice(MAGIC);
        b.extend_from_slice(&seal.version.to_le_bytes());
        b.extend_from_slice(&seal.scope.to_le_bytes());
        b.extend_from_slice(&seal.blocks.to_le_bytes());
        b.extend_from_slice(&seal.dictionary);
        b.extend_from_slice(&seal.core);
        b
    }
    /// Writes and syncs `dir/dictionary.seal`.
    pub(crate) fn write(dir: &Path, seal: &Seal) -> io::Result<Written> {
        let bytes = bytes_of(seal);
        let mut f = std::fs::OpenOptions::new().write(true).create_new(true).open(dir.join(SEAL_FILE))?;
        f.write_all(&bytes)?;
        f.sync_all()?;
        Ok(Written { len: bytes.len() as u64, sha256: Sha256::digest(&bytes).into() })
    }
    /// The seal named by `trailer`, checked against it (length, SHA-256, magic). Any failure is an error: the caller
    /// refuses the base.
    pub(crate) fn read(dir: &Path, trailer: Written) -> io::Result<Seal> {
        let bad = |m: &str| io::Error::new(io::ErrorKind::InvalidData, format!("dictionary seal: {m}"));
        if trailer.len != LEN as u64 { return Err(bad("unexpected length")) }
        let bytes = std::fs::read(dir.join(SEAL_FILE)).map_err(|e| bad(&format!("unreadable ({e})")))?;
        if bytes.len() != LEN || Sha256::digest(&bytes).as_slice() != trailer.sha256 { return Err(bad("does not match the manifest")) }
        if &bytes[..8] != MAGIC { return Err(bad("bad magic")) }
        Ok(Seal {
            version: u32::from_le_bytes(bytes[8..12].try_into().unwrap()),
            scope: u32::from_le_bytes(bytes[12..16].try_into().unwrap()),
            blocks: u64::from_le_bytes(bytes[16..24].try_into().unwrap()),
            dictionary: bytes[24..56].try_into().unwrap(),
            core: bytes[56..88].try_into().unwrap(),
        })
    }
    /// `TRIPLELIGHT_DICT_SEAL=1`: builds write `RDFSNAP9` (sealed) bases. Off by default until the seal's gates pass.
    /// Tests run in parallel in one process, so a test turns it on for its own thread (`seal_on_this_thread`).
    pub(crate) fn enabled() -> bool {
        #[cfg(test)]
        { SEAL_ON_THIS_THREAD.with(std::cell::Cell::get) }
        #[cfg(not(test))]
        {
            static ON: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
            *ON.get_or_init(|| std::env::var("TRIPLELIGHT_DICT_SEAL").as_deref() == Ok("1"))
        }
    }
    #[cfg(test)]
    thread_local! { static SEAL_ON_THIS_THREAD: std::cell::Cell<bool> = const { std::cell::Cell::new(false) }; }
    #[cfg(test)]
    pub(crate) fn seal_on_this_thread(on: bool) { SEAL_ON_THIS_THREAD.with(|c| c.set(on)) }
}

/// The manifest a build writes so the statistics producer can open the finished base before it is published; it is
/// removed before the real `MANIFEST` is written, so no reader ever sees it as a base.
pub(crate) const STAGED_MANIFEST: &str = "MANIFEST.staged";
/// Computes the planner statistics of a finished, unpublished base from its directory and staged manifest name
/// (`disk_snapshot::set_stats_producer` wraps the planner's producer, which takes the opened base).
pub(crate) type StagedProducer = dyn Fn(&std::path::Path, &str) -> std::io::Result<Vec<u8>> + Send + Sync;
static STATS_PRODUCER: std::sync::OnceLock<Box<StagedProducer>> = std::sync::OnceLock::new();
pub(crate) fn set_stats_producer(producer: Box<StagedProducer>) -> Result<(), Box<StagedProducer>> { STATS_PRODUCER.set(producer) }
#[cfg(test)]
thread_local! { static TEST_PRODUCER: std::cell::RefCell<Option<Box<StagedProducer>>> = const { std::cell::RefCell::new(None) }; }
/// Tests run in parallel in one process, so a test that needs a producer sets it for its own thread only.
#[cfg(test)]
pub(crate) fn set_stats_producer_on_this_thread(producer: Option<Box<StagedProducer>>) { TEST_PRODUCER.with(|p| *p.borrow_mut() = producer) }
/// Runs `f` with the registered producer, if any (in tests, this thread's).
pub(crate) fn with_stats_producer<R>(f: impl FnOnce(Option<&StagedProducer>) -> R) -> R {
    #[cfg(test)]
    { TEST_PRODUCER.with(|p| f(p.borrow().as_deref())) }
    #[cfg(not(test))]
    { f(STATS_PRODUCER.get().map(|p| &**p)) }
}
