//! Explicit derived graph for one immutable WDBench distribution. An
//! invalid source term retains a unique, reversible identity within the
//! pinned file. Never change the database's RDF parser for this dataset.
use super::{Term, bad, term};
use sha2::{Digest, Sha256};
use std::io::{self, BufRead, Seek};

const SHA256: [u8; 32] = [
    0xd5, 0x0a, 0xd1, 0x02, 0xd8, 0x3d, 0x02, 0x03, 0xe7, 0xe1, 0xb6, 0x59, 0x98, 0xb9, 0x1a, 0x37,
    0xdb, 0xf0, 0x4f, 0xa7, 0x13, 0xdb, 0x45, 0x8d, 0x68, 0x94, 0x57, 0x98, 0xbb, 0x15, 0x75, 0x1f,
];
const PREFIX: &str = "urn:wdbench:13741626:object:";
const SHARED: usize = 33_580_954;
pub(super) const COUNTS: [usize; 4] = [SHARED, 58_917_669, 8_604, 272_296_662];
const LANG_ID: usize = 258_462_371;
const LANGUAGE: &str = "x-wdbench";

#[derive(Default)]
pub(super) struct Variant {
    iris: usize,
    tags: usize,
}

impl Variant {
    pub fn identify(reader: &mut (impl BufRead + Seek)) -> io::Result<Self> {
        // Use the same file descriptor for the source check and conversion.
        let mut hash = Sha256::new();
        loop {
            let block = reader.fill_buf()?;
            if block.is_empty() {
                break;
            }
            hash.update(block);
            let len = block.len();
            reader.consume(len);
        }
        if hash.finalize().as_slice() != SHA256 {
            return Err(bad("expected the WDBench Zenodo 13741626 HDT SHA-256"));
        }
        reader.rewind()?;
        Ok(Self::default())
    }

    pub fn parse(&mut self, raw: &str, object_id: Option<usize>) -> io::Result<Term> {
        // Test every dictionary section, including language case folds.
        if raw.starts_with(PREFIX)
            || raw.starts_with('"')
                && raw
                    .rsplit_once('@')
                    .is_some_and(|(_, t)| t.eq_ignore_ascii_case(LANGUAGE))
        {
            return Err(bad("reserved WDBench identity present in source"));
        }
        match (term(raw), object_id) {
            (Err(_), Some(LANG_ID)) if raw.ends_with("\"@zh-classical") => {
                self.tags += 1;
                let value = raw.strip_suffix("zh-classical").unwrap();
                term(&format!("{value}{LANGUAGE}"))
            }
            (Err(_), Some(id)) if !raw.starts_with(['"', '_']) => {
                self.iris += 1;
                term(&format!("{PREFIX}{}", SHARED + id))
            }
            (parsed, _) => parsed,
        }
    }

    pub fn finish(&self, sections: [usize; 4]) -> io::Result<()> {
        if sections != COUNTS || (self.tags, self.iris) != (1, 54) {
            return Err(bad("unexpected WDBench dictionary or substitution count"));
        }
        eprintln!("derived WDBench 13741626: 1 language tag and 54 IRI substitutions");
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn substitutions_are_injective_and_their_ranges_are_reserved() {
        let mut v = Variant::default();
        let malformed = "http://:example.org";
        assert!(term(malformed).is_err());
        assert!(v.parse(malformed, None).is_err());
        let first = v.parse(malformed, Some(3)).unwrap();
        assert_eq!(first, term(&format!("{PREFIX}33580957")).unwrap());
        assert_ne!(first, v.parse(malformed, Some(4)).unwrap());
        assert!(v.parse(&format!("{PREFIX}33580957"), None).is_err());
        let label = "\"text\"@zh-classical";
        assert!(term(label).is_err());
        assert!(v.parse(label, Some(4)).is_err());
        assert_eq!(
            v.parse(label, Some(LANG_ID)).unwrap(),
            term("\"text\"@x-wdbench").unwrap()
        );
        assert!(v.parse("\"text\"@X-WDBench", None).is_err());
        assert!(v.parse("\"text\"@bad!", Some(LANG_ID)).is_err());
        assert!(v.parse("_:bad space", Some(6)).is_err());
        assert!(v.finish([SHARED, 58_917_669, 8_604, 272_296_662]).is_err());
        assert!(Variant::identify(&mut io::Cursor::new(b"another source")).is_err());
    }
}
