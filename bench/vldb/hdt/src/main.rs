//! Stream a trusted four-section SPO HDT benchmark into the external dictionary builder.
//! No HDT implementation or search index is linked into the database itself.
mod compare;
mod dictionary;
mod frame;
mod objects;
mod source;
mod wdbench;

use hdt::Hdt;
use hdt::containers::{Bitmap, ControlInfo, ControlType, Sequence};
use std::cell::Cell;
use std::fs::File;
use std::io::{self, BufRead, BufReader};
use std::path::Path;
use triplelight_rdf::{BlankNode, Literal, NamedNode, Term};
use triplelight_storage::external_build;

#[cfg(target_os = "linux")]
#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;

fn bad(error: impl std::fmt::Display) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, error.to_string())
}

// HDT stores unbracketed IRIs. Literals contain the raw lexical value, with
// suffixes after the final quote. Do not unescape a raw backslash again.
fn term(s: &str) -> io::Result<Term> {
    if let Some(rest) = s.strip_prefix('"') {
        let (value, suffix) = rest
            .rsplit_once('"')
            .ok_or_else(|| bad("unclosed literal"))?;
        let lit = if suffix.is_empty() {
            Literal::new_simple_literal(value)
        } else if let Some(lang) = suffix.strip_prefix('@') {
            Literal::new_language_tagged_literal(value, lang).map_err(bad)?
        } else if let Some(dt) = suffix.strip_prefix("^^<").and_then(|x| x.strip_suffix('>')) {
            Literal::new_typed_literal(value, NamedNode::new(dt).map_err(bad)?)
        } else {
            return Err(bad("unsupported literal suffix"));
        };
        Ok(lit.into())
    } else if let Some(node) = s.strip_prefix("_:") {
        Ok(BlankNode::new(node).map_err(bad)?.into())
    } else {
        Ok(NamedNode::new(s).map_err(bad)?.into())
    }
}

// Subject and object IDs share their prefix, but predicates have an
// independent namespace. Convert the three domains to one zero-based table.
#[derive(Clone, Copy, Debug)]
struct Domains {
    shared: usize,
    subjects: usize,
    predicates: usize,
    objects: usize,
}

impl Domains {
    fn from_sections(counts: [usize; 4]) -> io::Result<Self> {
        let [shared, subjects, predicates, objects] = counts;
        if counts
            .into_iter()
            .try_fold(0usize, usize::checked_add)
            .is_none_or(|n| n > u32::MAX as usize)
        {
            return Err(bad("HDT dictionary exceeds source code range"));
        }
        Ok(Self {
            shared,
            subjects: shared + subjects,
            predicates,
            objects: shared + objects,
        })
    }

    fn codes(self, subject: usize, p: usize, o: usize) -> io::Result<[u32; 3]> {
        if subject >= self.subjects || p == 0 || p > self.predicates || o == 0 || o > self.objects {
            return Err(bad("invalid HDT identifier"));
        }
        let predicate = self.subjects + p - 1;
        let object = if o <= self.shared {
            o - 1
        } else {
            self.subjects + self.predicates + (o - self.shared - 1)
        };
        Ok([subject as u32, predicate as u32, object as u32])
    }
}

// The two bitmaps delimit objects of one (S,P) pair and predicates of one
// subject. This scan needs only the encoded lists. Building HDT's reverse
// search index would allocate a sort record for each triple.
fn check_ends(ends: &Bitmap, n: usize, groups: usize) -> io::Result<()> {
    if n == 0
        || Some(ends.len()) != n.checked_next_multiple_of(64)
        || ends.num_ones() != groups
        // The bitmap reader pads to whole words. A padding bit must
        // never stand in for a missing boundary inside the list.
        || (n < ends.len() && ends.rank(n) != groups)
        || !ends.at_last_sibling(n - 1)
    {
        return Err(bad("inconsistent HDT adjacency list"));
    }
    Ok(())
}

fn edges(
    mut reader: impl BufRead,
    domains: Domains,
    expected: Option<usize>,
) -> io::Result<impl Iterator<Item = io::Result<[u32; 3]>>> {
    let control = ControlInfo::read(&mut reader).map_err(bad)?;
    if control.control_type != ControlType::Triples
        || control.format != "<http://purl.org/HDT/hdt#triplesBitmap>"
        || control.get("order").as_deref() != Some("1")
    {
        return Err(bad("expected bitmap triples in SPO order"));
    }
    let y = Bitmap::read(&mut reader).map_err(bad)?;
    let z = Bitmap::read(&mut reader).map_err(bad)?;
    let predicates = Sequence::read(&mut reader).map_err(bad)?;
    let objects = objects::Objects::read(reader)?;
    let n = objects.remaining();
    check_ends(&y, predicates.entries, domains.subjects)?;
    check_ends(&z, n, predicates.entries)?;
    if expected.is_some_and(|m| m != n) {
        return Err(bad(format!("expected {expected:?} triples, found {n}")));
    }
    eprintln!("{} predicate groups, {n} triples", predicates.entries);
    let (mut subject, mut pair) = (0, 0);
    let mut previous = None;
    Ok(objects.enumerate().map(move |(i, object)| {
        let row = domains.codes(subject, predicates.get(pair), object?)?;
        // The translation preserves the order of each HDT role. Require
        // strict SPO order before deduplication can mask a duplicate.
        if previous.replace(row).is_some_and(|prev| prev >= row) {
            return Err(bad("HDT triples not in strict SPO order"));
        }
        if z.at_last_sibling(i) {
            subject += usize::from(y.at_last_sibling(pair));
            pair += 1;
        }
        Ok(row)
    }))
}

fn import(
    file: &Path,
    directory: &Path,
    workers: usize,
    expected: Option<usize>,
    derived: bool,
) -> io::Result<()> {
    let mut reader = BufReader::with_capacity(1 << 20, File::open(file)?);
    let variant = derived
        .then(|| wdbench::Variant::identify(&mut reader))
        .transpose()?;
    Hdt::read_header(&mut reader).map_err(bad)?;
    // Hand the buffered reader across exactly once after all four
    // dictionary payloads have passed their checksum checks.
    let tail = Cell::new(None);
    let terms = dictionary::terms(reader, &tail, variant)?;
    let open = || {
        let (reader, counts) = tail
            .take()
            .ok_or_else(|| bad("incomplete HDT dictionary"))?;
        let domains = Domains::from_sections(counts)?;
        eprintln!("{domains:?}");
        edges(reader, domains, expected)
    };
    let triples = std::iter::once_with(open).flat_map(|result| -> Box<dyn Iterator<Item = _>> {
        match result {
            Ok(rows) => Box::new(rows),
            Err(e) => Box::new(std::iter::once(Err(e))),
        }
    });
    external_build::from_dictionary(directory, terms, triples, workers)
}

fn main() -> io::Result<()> {
    let args: Vec<_> = std::env::args_os().collect();
    if let [_, flag, hdt] = args.as_slice()
        && flag == "--compare-wdbench"
    {
        return compare::wdbench(hdt.as_ref());
    }
    let derived = args.last().is_some_and(|x| x == "--wdbench-13741626");
    let [_, input, output, workers, expected] = &args[..args.len() - usize::from(derived)] else {
        return Err(bad(concat!(
            "usage: triplelight-import-hdt FILE.hdt NEW_DIRECTORY WORKERS EXPECTED_TRIPLES [--wdbench-13741626]\n",
            "       triplelight-import-hdt --compare-wdbench FILE.hdt < direct.nt"
        )));
    };
    let parse = |x: &std::ffi::OsStr| x.to_string_lossy().parse::<usize>().map_err(bad);
    import(
        input.as_ref(),
        output.as_ref(),
        parse(workers)?,
        Some(parse(expected)?),
        derived,
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use hdt::dict_sect_pfc::DictSectPFC;
    use hdt::four_sect_dict::FourSectDict;
    use std::fs;

    pub(super) fn tiny(objects: [usize; 5]) -> Vec<u8> {
        let mut out = Vec::new();
        ControlInfo::global().write(&mut out).unwrap();
        let header = b"<urn:graph> <urn:test> <urn:fixture> .\n";
        ControlInfo::header(header.len()).write(&mut out).unwrap();
        out.extend_from_slice(header);
        let section =
            |terms: &[&str]| DictSectPFC::compress_iter(terms.iter().copied(), terms.len(), 16);
        let dict = FourSectDict {
            shared: section(&["urn:both"]),
            subjects: section(&["_:x", "urn:y"]),
            predicates: section(&["urn:both", "urn:p"]),
            objects: section(&["\"red\"@en", "urn:object"]),
        };
        dict.write(&mut out).unwrap();
        // S1 P1 O1,O3 / S1 P2 O2 / S2 P1 O1 / S3 P2 O3
        ControlInfo::bitmap_triples(1, 5).write(&mut out).unwrap();
        Bitmap::new(&[0b1110]).write(&mut out).unwrap();
        Bitmap::new(&[0b11110]).write(&mut out).unwrap();
        Sequence::new([1, 2, 1, 2]).write(&mut out).unwrap();
        Sequence::new(objects).write(&mut out).unwrap();
        out
    }

    #[test]
    fn four_sections_round_trip_shared_terms_and_report_trailing_data() {
        let dir = std::env::temp_dir().join(format!("tl-hdt-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        let hdt = dir.join("example.hdt");
        let data = tiny([1, 3, 2, 1, 3]);
        fs::write(&hdt, &data).unwrap();
        let db = dir.join("db");
        import(&hdt, &db, 2, Some(5), false).unwrap();
        let nt = dir.join("example.nt");
        fs::write(
            &nt,
            concat!(
                "<urn:both> <urn:both> <urn:both> .\n",
                "<urn:both> <urn:both> <urn:object> .\n",
                "<urn:both> <urn:p> \"red\"@en .\n",
                "_:x <urn:both> <urn:both> .\n",
                "<urn:y> <urn:p> <urn:object> .\n",
            ),
        )
        .unwrap();
        let control = dir.join("nt");
        triplelight_storage::build_disk_snapshot(&control, Some(&nt)).unwrap();
        let files = |path: &Path| {
            fs::read_dir(path)
                .unwrap()
                .map(|entry| {
                    let entry = entry.unwrap();
                    (entry.file_name(), fs::read(entry.path()).unwrap())
                })
                .collect::<std::collections::BTreeMap<_, _>>()
        };
        assert_eq!(files(&db), files(&control));
        let other = dir.join("other-source");
        assert!(import(&hdt, &other, 1, Some(5), true).is_err());
        assert!(!other.exists());
        let wrong = dir.join("wrong-count");
        assert!(import(&hdt, &wrong, 1, Some(4), false).is_err());
        assert!(!wrong.join("MANIFEST").exists());
        let mut extra = data.clone();
        extra.push(0);
        let mut corrupt = data.clone();
        *corrupt.last_mut().unwrap() ^= 1;
        let mut bad_dict = data.clone();
        let triples = data
            .windows(4)
            .rposition(|cookie| cookie == b"$HDT")
            .unwrap();
        bad_dict[triples - 1] ^= 1;
        let duplicate = tiny([1, 1, 2, 1, 3]);
        let inversion = tiny([3, 1, 2, 1, 3]);
        for (name, bytes) in [
            ("duplicate", &duplicate[..]),
            ("inversion", &inversion[..]),
            ("extra", &extra[..]),
            ("truncated", &data[..data.len() - 1]),
            ("crc", &corrupt[..]),
            ("dictionary-crc", &bad_dict[..]),
        ] {
            fs::write(&hdt, bytes).unwrap();
            let target = dir.join(name);
            assert!(import(&hdt, &target, 1, None, false).is_err());
            assert!(!target.join("MANIFEST").exists());
        }
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn padding_cannot_substitute_for_a_list_end() {
        assert!(check_ends(&Bitmap::new(&[0b101]), 3, 2).is_ok());
        assert!(check_ends(&Bitmap::new(&[0b1100]), 3, 2).is_err());
        assert!(check_ends(&Bitmap::new(&[1 << 63]), 64, 1).is_ok());
    }

    #[test]
    fn failed_final_chunk_or_tuple_cannot_publish() {
        // One (subject, predicate) list long enough to have emitted a
        // complete chunk before either failure is visible.
        let count = 20_003;
        let mut bytes = Vec::new();
        ControlInfo::global().write(&mut bytes).unwrap();
        ControlInfo::header(0).write(&mut bytes).unwrap();
        let values: Vec<_> = (1..=count).map(|i| format!("urn:o{i:05}")).collect();
        FourSectDict {
            shared: DictSectPFC::compress_iter([], 0, 16),
            subjects: DictSectPFC::compress_iter(["urn:s"], 1, 16),
            predicates: DictSectPFC::compress_iter(["urn:p"], 1, 16),
            objects: DictSectPFC::compress_iter(values.iter().map(String::as_str), count, 16),
        }
        .write(&mut bytes)
        .unwrap();
        ControlInfo::bitmap_triples(1, count as u32)
            .write(&mut bytes)
            .unwrap();
        Bitmap::new(&[1]).write(&mut bytes).unwrap();
        let mut ends = vec![0; count.div_ceil(64)];
        ends[(count - 1) / 64] = 1 << ((count - 1) % 64);
        Bitmap::new(&ends).write(&mut bytes).unwrap();
        Sequence::new([1]).write(&mut bytes).unwrap();
        let mut ids: Vec<_> = (1..=count).collect();
        let mut valid = bytes.clone();
        Sequence::new(&ids).write(&mut valid).unwrap();
        let dir = std::env::temp_dir().join(format!("tl-hdt-late-{}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        let input = dir.join("long.hdt");
        fs::write(&input, &valid).unwrap();
        import(&input, &dir.join("control"), 1, Some(count), false).unwrap();
        *valid.last_mut().unwrap() ^= 1;
        ids[count - 1] += 1;
        Sequence::new(&ids).write(&mut bytes).unwrap();
        for (case, data) in [("crc", valid), ("final-id", bytes)] {
            fs::write(&input, data).unwrap();
            let target = dir.join(case);
            assert!(import(&input, &target, 1, Some(count), false).is_err());
            assert!(!target.join("MANIFEST").exists());
        }
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn lexical_values_are_raw_and_language_and_datatype_are_checked() {
        let q = "hello \"quoted\" \\n";
        assert_eq!(
            term(&format!("\"{q}\"")).unwrap(),
            Term::from(Literal::new_simple_literal(q))
        );
        assert_eq!(
            term("\"123\"^^<urn:t>").unwrap().to_string(),
            "\"123\"^^<urn:t>"
        );
        assert!(term("\"x\"@!").is_err());
        assert!(term("\"x").is_err());
        assert!(term("not a URL").is_err());
        assert!(term("\"x\"^^oops").is_err());
    }

    #[test]
    fn identifiers_do_not_cross_role_domains() {
        let d = Domains {
            shared: 3,
            subjects: 5,
            predicates: 4,
            objects: 6,
        };
        assert_eq!(d.codes(4, 4, 3).unwrap(), [4, 8, 2]);
        assert_eq!(d.codes(0, 1, 4).unwrap(), [0, 5, 9]);
        for (s, p, o) in [(5, 1, 1), (1, 0, 1), (1, 5, 1), (1, 2, 7), (0, 2, 0)] {
            assert!(d.codes(s, p, o).is_err());
        }
    }
}
