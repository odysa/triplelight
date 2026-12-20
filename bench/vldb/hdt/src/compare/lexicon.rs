//! A lossless lookup table for the original HDT dictionary. A hash chooses
//! candidate slots only. All successful lookups compare the full byte string.
//! Predicate codes have their own namespace even when the same IRI is a node.
use super::{Domains, bad};
use std::hash::{BuildHasher, RandomState};
use std::io;

const PAGE: usize = 1 << 18;
const GROUP: usize = 8;
const MASK: u32 = (1 << 29) - 1;

/// Encode each suffix against the first string of a small group. Unlike a
/// chain of deltas this allows an equality check with just two byte slices.
/// The 32-bit offsets are local to a page, including when the full dictionary
/// occupies several GiB. Only the common prefix length is clipped.
#[derive(Default)]
struct Page {
    ends: Vec<u32>,
    bytes: Vec<u8>,
}

impl Page {
    fn record(&self, n: usize) -> &[u8] {
        let start = if n == 0 { 0 } else { self.ends[n - 1] };
        &self.bytes[start as usize..self.ends[n] as usize]
    }

    fn push(&mut self, raw: &[u8]) -> io::Result<()> {
        let n = self.ends.len();
        let prefix = if n.is_multiple_of(GROUP) {
            0
        } else {
            self.record(n - n % GROUP)[1..]
                .iter()
                .zip(raw)
                .take(255)
                .take_while(|(x, y)| x == y)
                .count()
        };
        let end = u32::try_from(self.bytes.len() + 1 + raw.len() - prefix)
            .map_err(|_| bad("lexical page too large"))?;
        self.ends.push(end);
        self.bytes.push(prefix as u8);
        self.bytes.extend_from_slice(&raw[prefix..]);
        if self.ends.len() == PAGE {
            self.bytes.shrink_to_fit();
        }
        Ok(())
    }

    fn matches(&self, n: usize, raw: &[u8]) -> bool {
        let record = self.record(n);
        let prefix = record[0] as usize;
        raw.len() == prefix + record.len() - 1
            && raw[prefix..] == record[1..]
            && (prefix == 0 || raw[..prefix] == self.record(n - n % GROUP)[1..1 + prefix])
    }
}

pub(super) struct Lexicon {
    domains: Domains,
    pages: Vec<Page>,
    slots: Vec<u32>,
    seed: RandomState,
    count: usize,
}

impl Lexicon {
    pub(super) fn new(domains: Domains) -> io::Result<Self> {
        let n = domains.subjects + domains.predicates + domains.objects - domains.shared;
        if n == 0 || n > MASK as usize {
            return Err(bad("dictionary exceeds comparison code range"));
        }
        let capacity = (n + n.div_ceil(3)).next_power_of_two();
        Ok(Self {
            domains,
            pages: Vec::new(),
            slots: vec![0; capacity],
            seed: RandomState::new(),
            count: 0,
        })
    }

    fn predicate(&self, id: usize) -> bool {
        (self.domains.subjects..self.domains.subjects + self.domains.predicates).contains(&id)
    }

    // A nonzero slot stores a one-based code and three hash bits. The load
    // factor is at most 3/4, so linear probing always reaches a vacant slot.
    fn probe(&self, raw: &[u8], predicate: bool) -> Result<u32, (usize, u32)> {
        let hash = self.seed.hash_one(raw);
        let tag = (hash >> 32) as u32 & !MASK;
        let mask = self.slots.len() - 1;
        let mut slot = hash as usize & mask;
        loop {
            let code = self.slots[slot];
            if code == 0 {
                return Err((slot, tag));
            }
            if code & !MASK == tag {
                let id = ((code & MASK) - 1) as usize;
                if self.predicate(id) == predicate && self.pages[id / PAGE].matches(id % PAGE, raw)
                {
                    return Ok(id as u32);
                }
            }
            slot = (slot + 1) & mask;
        }
    }

    pub(super) fn push(&mut self, raw: &[u8]) -> io::Result<()> {
        let id = self.count;
        let d = self.domains;
        if id >= d.subjects + d.predicates + d.objects - d.shared {
            return Err(bad("excess lexical entry"));
        }
        let Err((slot, tag)) = self.probe(raw, self.predicate(id)) else {
            return Err(bad("duplicate HDT lexical entry in one namespace"));
        };
        if id.is_multiple_of(PAGE) {
            self.pages.push(Page::default());
        }
        self.pages[id / PAGE].push(raw)?;
        self.slots[slot] = tag | (id as u32 + 1);
        self.count += 1;
        Ok(())
    }

    pub(super) fn reserved_bytes(&self) -> usize {
        let storage = self
            .pages
            .iter()
            .map(|p| p.bytes.capacity() + p.ends.capacity() * 4)
            .sum::<usize>();
        storage + self.slots.capacity() * 4 + self.pages.capacity() * std::mem::size_of::<Page>()
    }

    pub(super) fn code(&self, raw: &[u8], predicate: bool) -> Option<u32> {
        self.probe(raw, predicate).ok()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn prefixes_cross_pages_and_utf8_boundaries_without_aliasing() {
        let n = PAGE + 12;
        let mut lex = Lexicon::new(Domains::from_sections([0, n, 1, 0]).unwrap()).unwrap();
        let common = "x".repeat(256);
        let value = |i: usize| match i {
            0..=7 => format!("urn:{}", char::from_u32(0x4e00 + i as u32).unwrap()),
            8..=15 => format!("{common}{}", i),
            _ => format!("urn:element-{i}"),
        };
        for i in 0..n {
            lex.push(value(i).as_bytes()).unwrap()
        }
        lex.push(value(0).as_bytes()).unwrap();
        for i in (0..n).rev() {
            let text = value(i);
            assert_eq!(lex.code(text.as_bytes(), false), Some(i as u32));
            assert_eq!(lex.code(format!("{text}!").as_bytes(), false), None);
        }
        assert_eq!(lex.code(value(0).as_bytes(), true), Some(n as u32));
        assert_eq!(lex.code(value(1).as_bytes(), true), None);
        assert!(lex.push(b"excess").is_err());
    }

    #[test]
    fn collisions_require_actual_byte_equality() {
        let mut lex = Lexicon::new(Domains::from_sections([0, 4, 0, 0]).unwrap()).unwrap();
        let first = b"first";
        lex.push(first).unwrap();
        let other = (0..)
            .map(|n| n.to_string())
            .find(|s| {
                let a = lex.seed.hash_one(first.as_slice());
                let b = lex.seed.hash_one(s.as_bytes());
                a & 7 == b & 7 && a >> 61 == b >> 61
            })
            .unwrap();
        assert_eq!(lex.code(other.as_bytes(), false), None);
        lex.push(other.as_bytes()).unwrap();
        assert_eq!(lex.code(other.as_bytes(), false), Some(1));
        assert!(lex.push(first).is_err());
    }
}
