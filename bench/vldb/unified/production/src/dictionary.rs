//! Standalone, immutable RDF terms for any relation with a verified SPO export.
//! Never open a native permutation or create an empty substitute snapshot.
use crate::{
    Receipt,
    contract::{Index, ORDERS, Work},
    disk_index,
    image::invalid,
    lazy_dictionary::{DictionaryCache, LazyIndex, Order, UNIFIED_FILE},
    model::{TermId, id_tag},
    native,
    storage::Dictionary,
};
use sha2::{Digest, Sha256};
use std::{fs, io, path::Path};
use triplelight_rdf::{Term, TermRef};

pub struct Terms {
    words: LazyIndex,
    rows: u64,
    sha: String,
}

fn unsupported() -> io::Error {
    io::Error::new(
        io::ErrorKind::Unsupported,
        "expected a stripped, unified RDFSNAP4/6 default graph with a native ID receipt",
    )
}

impl Terms {
    /// Opening reads only the manifest and dictionary in a stripped directory.
    /// The caller must keep both immutable. A receipt comes from a verified
    /// native export and is compared byte-for-byte at the two digest boundaries.
    pub fn open(root: impl AsRef<Path>, receipt: &Receipt) -> io::Result<Self> {
        let root = root.as_ref();
        if receipt["schema"] != "triplelight-unified-production-1"
            || receipt["order"] != "SPO"
            || receipt["encoding"] != "u64le[3]"
        {
            return Err(unsupported());
        }
        let rows = receipt["rows"].as_u64().ok_or_else(unsupported)?;
        let sha = receipt["dump_sha256"].as_str().ok_or_else(unsupported)?;
        if rows
            .checked_mul(24)
            .is_none_or(|bytes| receipt["dump_bytes"] != bytes)
            || sha.len() != 64
            || !sha.bytes().all(|b| b.is_ascii_hexdigit())
        {
            return Err(invalid("invalid native dump receipt"));
        }
        let mut found = 0;
        for entry in fs::read_dir(root)? {
            let file = entry?;
            if !file.file_type()?.is_file() {
                return Err(unsupported());
            }
            match file.file_name().to_str() {
                Some("MANIFEST") => {
                    if file.metadata()?.len() > 234 {
                        return Err(unsupported());
                    }
                    found |= 1;
                }
                Some(UNIFIED_FILE) => found |= 2,
                _ => return Err(unsupported()),
            }
        }
        if found != 3 {
            return Err(unsupported());
        }
        let manifest = fs::read(root.join("MANIFEST"))?;
        let (at, shares) = match (receipt["layout"].as_str(), manifest.get(..8)) {
            (Some("B"), Some(b"RDFSNAP4")) => (8, 9),
            (Some("A" | "C"), Some(b"RDFSNAP6"))
                if manifest.get(8..10) == Some(&[triplelight_storage::REQUIRED_ORDERS, 0]) =>
            {
                (10, 7)
            }
            (Some("B"), Some(b"RDFSNAP6"))
                if manifest.get(8..10) == Some(&[triplelight_storage::ALL_ORDERS, 0]) =>
            {
                (10, 9)
            }
            _ => return Err(unsupported()),
        };
        if manifest.len() != at + 32 * (shares - 2) || receipt["manifest_bytes"] != manifest.len() {
            return Err(invalid("manifest length mismatch"));
        }
        let file = root.join(UNIFIED_FILE);
        let (bytes, fingerprint) = native::dictionary(&file)?;
        if receipt["dictionary_bytes"] != bytes || receipt["dictionary_sha256"] != fingerprint {
            return Err(invalid("dictionary export mismatch"));
        }
        let words =
            LazyIndex::open_shared(&file, Order::Unified, DictionaryCache::with_shares(shares))?;
        if words.identity() != manifest[at..at + 32] {
            return Err(invalid("dictionary identity mismatch"));
        }
        Ok(Self {
            words,
            rows,
            sha: sha.into(),
        })
    }

    pub fn rows(&self) -> u64 {
        self.rows
    }

    /// Check the full ordered SPO relation before attaching a new reader.
    /// Return startup work separately. Verification can warm the index, so
    /// it belongs outside a measured query and is never a cold-cache proof.
    pub fn verify_relation<T: Index>(&self, index: &T) -> io::Result<Work> {
        let mut work = Work::default();
        let mut prev = None;
        let mut count = 0u64;
        let mut valid = true;
        let mut sha = Sha256::new();
        let mut bytes = Vec::with_capacity(24 * 1024);
        index.visit(ORDERS[0], &[], 0, None, &mut work, &mut |row| {
            if count >= self.rows || row.contains(&0) || prev.is_some_and(|old| old >= row) {
                valid = false;
                return false;
            }
            count += 1;
            prev = Some(row);
            for id in row {
                bytes.extend_from_slice(&id.to_le_bytes());
            }
            if bytes.len() == 24 * 1024 {
                sha.update(&bytes);
                bytes.clear();
            }
            true
        });
        sha.update(bytes);
        if !valid || count != self.rows || native::digest_hex(sha) != self.sha {
            return Err(invalid("candidate SPO differs from the native export"));
        }
        Ok(work)
    }

    /// Process-wide cache counters for term lookup and ID lookup separately.
    pub fn cache_trace(&self) -> Option<[[u64; 5]; 2]> {
        let all = disk_index::cache_trace_enabled().then(disk_index::cache_trace_snapshot)?;
        Some([all[6], all[7]])
    }
}

impl Dictionary for Terms {
    fn lookup(&self, term: &Term) -> io::Result<Option<TermId>> {
        Ok(self
            .words
            .find_term(term.to_string().as_bytes())?
            .map(|p| p.0))
    }
    fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> io::Result<()> {
        self.words.with_id(id, f)
    }
    fn with_terms(&self, ids: &[TermId], f: &mut dyn FnMut(usize, TermRef<'_>)) -> io::Result<()> {
        self.words.with_ids(ids, f)
    }
    fn resolve(&self, id: TermId) -> io::Result<Term> {
        let mut result = None;
        self.with_term(id, &mut |term| result = Some(term.into_owned()))?;
        result.ok_or_else(|| invalid("dictionary omitted the requested ID"))
    }
    fn iri_ids_in_text_order(&self) -> bool {
        true
    }
    fn literal_text_bound(&self, text: &str, strict: bool) -> io::Result<Option<TermId>> {
        let bound = self
            .words
            .text_lower_bound(id_tag::LITERAL, text.as_bytes(), strict)?;
        Ok(Some(bound.unwrap_or(TermId((id_tag::LITERAL + 1) << 60))))
    }
}
