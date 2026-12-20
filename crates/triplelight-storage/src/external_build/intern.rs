//! Reuse IDs by probing records already in the shard's pending sort run.
//! The hints never own term text. A collision or a flush can lose a hit, but
//! comparing the complete record prevents two different RDF terms from aliasing.
use super::{Builder, DEDUP_MAP_MAX, DedupShard, MAX_TERM, bad};
use std::fs::OpenOptions;
use std::io::{self, BufRead, BufWriter, Write};
use std::path::Path;

const LOCALS: u64 = 1 << 56;
// Even at the maximum 128 MiB run, 16-byte entries alone limit a run
// to 2^23 hints. A byte of the hash filters collisions before touching text.
const POSITION: u32 = 0x00ff_ffff;

fn hash(mut bytes: &[u8]) -> u64 {
    const K: u64 = 0x517cc1b727220a95;
    let mut h = 0u64;
    while bytes.len() >= 8 {
        let w = u64::from_ne_bytes(bytes[..8].try_into().unwrap());
        h = (h.rotate_left(5) ^ w).wrapping_mul(K);
        bytes = &bytes[8..];
    }
    if bytes.len() >= 4 {
        let w = u32::from_ne_bytes(bytes[..4].try_into().unwrap()) as u64;
        h = (h.rotate_left(5) ^ w).wrapping_mul(K);
        bytes = &bytes[4..];
    }
    if bytes.len() >= 2 {
        let w = u16::from_ne_bytes(bytes[..2].try_into().unwrap()) as u64;
        h = (h.rotate_left(5) ^ w).wrapping_mul(K);
        bytes = &bytes[2..];
    }
    if let Some(&b) = bytes.first() {
        h = (h.rotate_left(5) ^ b as u64).wrapping_mul(K);
    }

    h
}

struct Shard {
    hints: Vec<u32>,
    prefix: u64,
    next: u64,
    lookback: u64,
    sorted_bytes: u64,
}

impl Shard {
    fn new(shard: usize, map_bytes: usize, input_bytes: u64) -> io::Result<Self> {
        // One four-byte hint per ~32 bytes of sort run, never more hint bytes
        // than the source bytes in small shards.
        let bytes = input_bytes.min(map_bytes.min(DEDUP_MAP_MAX) as u64) as usize;
        let slots = bytes / size_of::<u32>();
        let mut hints = Vec::new();
        hints.try_reserve_exact(slots).map_err(io::Error::other)?;
        hints.resize(slots, 0);
        Ok(Self {
            hints,
            prefix: (shard as u64) << 56,
            next: 0,
            lookback: 0,
            sorted_bytes: 0,
        })
    }

    /// Return the scratch reference for this occurrence. Zero introduces
    /// the next dense ID. A reuse names an earlier ID by backward distance.
    fn intern(&mut self, b: &mut Builder, term: &str) -> io::Result<u32> {
        let text = term.as_bytes();
        if text.len() > MAX_TERM || text.contains(&0) {
            return Err(bad("invalid or oversized encoded RDF term"));
        }
        let key = hash(text);
        let tag = (key as u32) << 24;
        let index = |part: u32| ((u64::from(part) * self.hints.len() as u64) >> 32) as usize;
        let first = index((key >> 32) as u32);
        let second = index(key as u32);
        // Use the first empty slot. When both are occupied, alternate victims
        // so a hot group sharing one slot can still settle into the others.
        let mut slot = if self.next & 1 == 0 { first } else { second };
        for i in [first, second] {
            let Some(&hint) = self.hints.get(i) else {
                break;
            };
            if hint == 0 {
                slot = i;
                break;
            }
            if hint & !POSITION == tag
                && let Some(local) = b.pending_local(hint & POSITION, text)
            {
                // Only pending records can hit, so even on enormous inputs this
                // distance never exceeds the number of entries in one sort run.
                let distance = self.next - local;
                self.lookback = self.lookback.max(distance);
                return u32::try_from(distance)
                    .map_err(|_| bad("dedup reference exceeds scratch width"));
            }
        }
        #[cfg(feature = "rdf-12")]
        if term.starts_with("<<(") {
            b.push_parts(term)?;
        }
        if self.next >= LOCALS {
            return Err(bad("too many local term IDs"));
        }
        let local = self.next;
        self.next += 1;
        let hint = b.push_assignment(text, self.prefix | local, 0)?;
        self.sorted_bytes += (text.len() + 10) as u64;
        if let Some(entry) = self.hints.get_mut(slot) {
            *entry = if (1..=POSITION).contains(&hint) {
                tag | hint
            } else {
                0
            };
        }
        Ok(0)
    }
    fn finish(self, rows: std::path::PathBuf, triples: u64) -> DedupShard {
        if std::env::var_os("TRIPLELIGHT_DEDUP_TRACE").is_some() {
            eprintln!(
                "[dedup shard {}] triples={triples} local_ids={} slots={} lookback={} record_bytes_to_sort={}",
                self.prefix >> 56,
                self.next,
                self.hints.len(),
                self.lookback,
                self.sorted_bytes
            );
        }
        DedupShard {
            rows,
            locals: self.next,
            lookback: self.lookback,
            triples,
        }
    }
}

impl Builder {
    fn pending_local(&self, hint: u32, text: &[u8]) -> Option<u64> {
        let record = self.terms.pending_record(hint)?;
        let n = text.len();
        // Row-less RDF 1.2 parts have no local ID, even on an exact text match.
        if record.len() != n + 10 || record[n + 9] != 0 || &record[..n] != text {
            return None;
        }
        Some(u64::from_be_bytes(record[n + 1..n + 9].try_into().unwrap()) & (LOCALS - 1))
    }
}

pub(super) fn parse(
    dir: &Path,
    shard: usize,
    b: &mut Builder,
    input: impl BufRead,
    map_bytes: usize,
    input_bytes: u64,
) -> io::Result<DedupShard> {
    let path = dir.join(format!(".rows-{shard}"));
    let file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&path)?;
    let mut rows = BufWriter::with_capacity(1 << 20, file);
    let mut keys = Shard::new(shard, map_bytes, input_bytes)?;
    let mut triples = 0;
    triplelight_core::ntriples::for_each_ntriples_raw(input, |s, p, o| {
        triples = b.count_local_row()?;
        let mut row = [[0; 4]; 3];
        for (field, term) in row.iter_mut().zip([s, p, o]) {
            *field = keys.intern(b, term)?.to_be_bytes();
        }
        rows.write_all(row.as_flattened())
    })?;
    rows.flush()?;
    Ok(keys.finish(path, triples))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::external_build::{FREE_POS, FREE_ROW};

    #[test]
    fn a_hot_colliding_group_keeps_independent_secondary_slots() {
        // Find six terms that would evict each other in a direct-mapped table.
        // Generate them here so the test also works on big-endian machines.
        let mut terms = Vec::new();
        let mut used = [false; 64];
        used[0] = true;
        for i in 0..10000 {
            let text = format!("<urn:item-{i}>");
            let key = hash(text.as_bytes());
            let second = (key as u32 >> 26) as usize;
            if key >> 58 == 0 && !used[second] {
                terms.push(text);
                used[second] = true;
                if terms.len() == 6 {
                    break;
                }
            }
        }
        assert_eq!(terms.len(), 6);
        let mut shard = Shard::new(0, used.len() * size_of::<u32>(), 4096).unwrap();
        let mut b = Builder::new(&std::env::temp_dir()).unwrap();
        for pass in 0..100 {
            for (i, text) in terms.iter().enumerate() {
                let distance = shard.intern(&mut b, text).unwrap();
                assert_eq!(distance as usize, if pass == 0 { 0 } else { 6 - i });
            }
        }
        assert_eq!(shard.next, 6);

        // A high-cardinality prefix can leave every slot occupied by a
        // previous run. The same group should converge again after a few misses.
        shard.hints.fill(u32::MAX);
        for _ in 0..6 {
            for text in &terms {
                shard.intern(&mut b, text).unwrap();
            }
        }
        for text in &terms {
            assert_ne!(shard.intern(&mut b, text).unwrap(), 0);
        }
    }

    #[test]
    fn lookback_covers_only_the_longest_reuse() {
        let mut b = Builder::new(&std::env::temp_dir()).unwrap();
        let mut shard = Shard::new(1, 4096, 4096).unwrap();
        shard.next = u64::from(u32::MAX);
        for (text, code) in [("A", 0), ("B", 0), ("C", 0), ("A", 3), ("C", 1)] {
            assert_eq!(shard.intern(&mut b, text).unwrap(), code);
        }
        assert_eq!(shard.lookback, 3);
        assert_eq!(shard.next, (1u64 << 32) + 2);
        b.terms.finish().unwrap();
        assert_eq!(shard.intern(&mut b, "A").unwrap(), 0);
        assert_eq!(shard.lookback, 3);
    }

    #[test]
    fn collisions_and_stale_hints_never_alias_terms() {
        let mut b = Builder::new(&std::env::temp_dir()).unwrap();
        let mut shard = Shard::new(7, size_of::<u32>(), 4096).unwrap();
        // Same length, single slot and same tag on either byte order. Only
        // the comparison of the complete RDF text distinguishes these terms.
        let (a, other) = ("<urn:aa>", "<urn:ab>");
        assert_eq!(hash(a.as_bytes()) as u8, hash(other.as_bytes()) as u8);
        for (text, code) in [(a, 0), (a, 1), (other, 0), (a, 0), (a, 1)] {
            assert_eq!(shard.intern(&mut b, text).unwrap(), code);
        }
        // The third record of a fresh run can be an RDF 1.2 part whose text
        // matches the previous hint. It has no valid row assignment.
        b.terms.finish().unwrap();
        let mut part = a.as_bytes().to_vec();
        part.push(0);
        part.extend_from_slice(&FREE_ROW.to_be_bytes());
        part.push(FREE_POS);
        for _ in 0..3 {
            b.terms.push_slice(&part).unwrap();
        }
        assert_eq!(shard.intern(&mut b, a).unwrap(), 0);
        assert_eq!(shard.intern(&mut b, a).unwrap(), 1);
        assert!(shard.intern(&mut b, "A\0").is_err());
        shard.next = LOCALS;
        let err = shard.intern(&mut b, "B").unwrap_err();
        assert_eq!(err.kind(), io::ErrorKind::InvalidData);
    }
}
