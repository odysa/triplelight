//! Cross-check the two archived graph releases before any RDF substitutions.
//! A row must match an exact triple and every HDT triple must be visited.
//! Streaming the source requires no sort or second copy of the expanded text.
mod lexicon;

use super::{Domains, bad, dictionary, edges, source, wdbench};
use hdt::Hdt;
use lexicon::Lexicon;
use sha2::{Digest, Sha256};
use std::fs::File;
use std::io::{self, BufRead, BufReader, Read, Seek};
use std::path::Path;

const WDBENCH_ROWS: usize = 1_257_169_959;
const MAX_ROW: u64 = 32 << 20;
const HDT_EDGES: usize = 1_253_567_798;

/// The sorted HDT edge list can be indexed by subject. Predicate ranks
/// occupy two bytes here. The lexical table retains their full codes.
struct Graph {
    terms: Lexicon,
    starts: Vec<u32>,
    predicates: Vec<u16>,
    objects: Vec<u32>,
    seen: Vec<u64>,
}

#[derive(Debug, PartialEq)]
enum Outcome {
    New,
    Repeated,
    MissingSubject,
    MissingPredicate,
    MissingObject,
    MissingEdge,
}

impl Graph {
    fn read(
        mut reader: BufReader<impl Read + Seek>,
        counts: [usize; 4],
        n: usize,
    ) -> io::Result<Self> {
        let domains = Domains::from_sections(counts)?;
        if domains.predicates > 1 << 16 || n > u32::MAX as usize {
            return Err(bad("graph too large for release check"));
        }
        Hdt::read_header(&mut reader).map_err(bad)?;
        let mut terms = Lexicon::new(domains)?;
        dictionary::visit_raw(&mut reader, counts, |raw| terms.push(raw))?;
        eprintln!("{} bytes reserved by lexical index", terms.reserved_bytes());
        eprintln!(
            "checked {} HDT dictionary fields",
            counts.iter().sum::<usize>()
        );
        let mut starts = Vec::with_capacity(domains.subjects + 1);
        let mut predicates = Vec::with_capacity(n);
        let mut objects = Vec::with_capacity(n);
        for row in edges(reader, domains, Some(n))? {
            let [s, p, o] = row?;
            if starts.len() == s as usize {
                starts.push(objects.len() as u32);
            }
            predicates.push((p as usize - domains.subjects) as u16);
            objects.push(o);
        }
        if starts.len() != domains.subjects || objects.len() != n {
            return Err(bad("incomplete HDT edge list"));
        }
        starts.push(n as u32);
        eprintln!("checked {n} ordered HDT triples");
        Ok(Self {
            terms,
            starts,
            predicates,
            objects,
            seen: vec![0; n.div_ceil(64)],
        })
    }

    fn mark(&mut self, [s, p, o]: [&[u8]; 3]) -> Outcome {
        let Some(subject) = self
            .terms
            .code(s, false)
            .map(|x| x as usize)
            .filter(|&i| i + 1 < self.starts.len())
        else {
            return Outcome::MissingSubject;
        };
        let Some(predicate) = self.terms.code(p, true) else {
            return Outcome::MissingPredicate;
        };
        let Some(object) = self.terms.code(o, false) else {
            return Outcome::MissingObject;
        };
        let key = (
            (predicate as usize - (self.starts.len() - 1)) as u16,
            object,
        );
        let mut lo = self.starts[subject] as usize;
        let end = self.starts[subject + 1] as usize;
        let mut hi = end;
        while lo < hi {
            let mid = lo + (hi - lo) / 2;
            if (self.predicates[mid], self.objects[mid]) < key {
                lo = mid + 1;
            } else {
                hi = mid;
            }
        }
        if lo == end || (self.predicates[lo], self.objects[lo]) != key {
            return Outcome::MissingEdge;
        }
        let mask = 1 << (lo % 64);
        let word = &mut self.seen[lo / 64];
        if *word & mask != 0 {
            Outcome::Repeated
        } else {
            *word |= mask;
            Outcome::New
        }
    }

    fn compare(&mut self, mut input: impl BufRead) -> io::Result<Comparison> {
        let mut report = Comparison::default();
        let mut hash = Sha256::new();
        let mut line = Vec::new();
        let mut scratch = Vec::new();
        loop {
            line.clear();
            let n = input
                .by_ref()
                .take(MAX_ROW + 1)
                .read_until(b'\n', &mut line)?;
            if n as u64 > MAX_ROW {
                return Err(bad("source row exceeds 32 MiB"));
            }
            if n == 0 {
                break;
            }
            hash.update(&line);
            report.bytes += n as u64;
            report.rows += 1;
            let fields = source::parse(&line, &mut scratch)
                .map_err(|e| bad(format!("invalid source row {}: {e}", report.rows)))?;
            let result = self.mark(fields);
            match result {
                Outcome::New => report.distinct += 1,
                Outcome::Repeated => report.duplicates += 1,
                _ => {
                    let index = match result {
                        Outcome::MissingSubject => 0,
                        Outcome::MissingPredicate => 1,
                        Outcome::MissingObject => 2,
                        _ => 3,
                    };
                    if report.missing[index] < 4 {
                        eprintln!("row {}: {result:?}", report.rows);
                    }
                    report.missing[index] += 1;
                }
            }
            if report.rows == 1_000_000 || report.rows.is_multiple_of(50_000_000) {
                eprintln!(
                    "{} rows, {} repeated, unmatched {:?}",
                    report.rows, report.duplicates, report.missing
                );
            }
        }
        use std::fmt::Write;
        for byte in hash.finalize() {
            write!(report.sha256, "{byte:02x}").map_err(bad)?;
        }
        let covered = self
            .seen
            .iter()
            .map(|x| x.count_ones() as usize)
            .sum::<usize>();
        if covered != report.distinct {
            return Err(bad("inconsistent triple coverage"));
        }
        Ok(report)
    }
}

#[derive(Default, Debug)]
struct Comparison {
    bytes: u64,
    sha256: String,
    rows: usize,
    distinct: usize,
    duplicates: usize,
    missing: [usize; 4],
}

impl Comparison {
    fn complete(&self, lines: usize, edges: usize) -> bool {
        self.rows == lines
            && self.distinct == edges
            && self.missing == [0; 4]
            && self.distinct + self.duplicates == lines
    }
}

pub(super) fn wdbench(hdt: &Path) -> io::Result<()> {
    let mut reader = BufReader::with_capacity(1 << 20, File::open(hdt)?);
    wdbench::Variant::identify(&mut reader)?;
    let mut graph = Graph::read(reader, wdbench::COUNTS, HDT_EDGES)?;
    let report = graph.compare(BufReader::with_capacity(1 << 20, io::stdin().lock()))?;
    let equal = report.complete(WDBENCH_ROWS, HDT_EDGES);
    println!(
        concat!(
            "{{\"source_sha256\":\"{}\",\"bytes\":{},\"rows\":{},",
            "\"hdt_edges\":{},\"covered\":{},\"repetitions\":{},",
            "\"absent_subject\":{},\"absent_predicate\":{},\"absent_object\":{},",
            "\"absent_edge\":{},\"equal_field_sets\":{}}}"
        ),
        report.sha256,
        report.bytes,
        report.rows,
        HDT_EDGES,
        report.distinct,
        report.duplicates,
        report.missing[0],
        report.missing[1],
        report.missing[2],
        report.missing[3],
        equal
    );
    if !equal {
        return Err(bad("WDBench field sets or source counts differ"));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    const SOURCE: &str = concat!(
        "<urn:y> <urn:p> <urn:object> .\n",
        "_:x <urn:both> <urn:both> .\n",
        "<urn:both> <urn:p> \"r\\u0065d\"@en .\n",
        "<urn:both> <urn:both> <urn:both> .\n",
        "<urn:both> <urn:both> <urn:object> .\n",
        "<urn:both> <urn:p> \"red\"@en .\n",
    );

    fn reader(bytes: &[u8]) -> BufReader<io::Cursor<&[u8]>> {
        BufReader::new(io::Cursor::new(bytes))
    }

    fn graph() -> Graph {
        let data = crate::tests::tiny([1, 3, 2, 1, 3]);
        Graph::read(reader(&data), [1, 2, 2, 2], 5).unwrap()
    }

    #[test]
    fn equal_sets_ignore_row_order_and_count_repeated_escaped_spellings() {
        let r = graph().compare(SOURCE.as_bytes()).unwrap();
        assert!(r.complete(6, 5), "{r:?}");
        assert_eq!(r.duplicates, 1);
        assert_eq!(r.bytes, SOURCE.len() as u64);
        assert_eq!(r.sha256.len(), 64);
        assert!(!r.complete(5, 5));
        assert!(!r.complete(6, 6));
    }

    #[test]
    fn absent_edges_and_extra_copies_do_not_cancel() {
        let changes = [
            ("<urn:no> <urn:p> <urn:object>", [1, 0, 0, 0]),
            ("<urn:y> <urn:object> <urn:object>", [0, 1, 0, 0]),
            ("<urn:y> <urn:p> \"lost\"", [0, 0, 1, 0]),
            ("<urn:y> <urn:p> <urn:both>", [0, 0, 0, 1]),
            ("<urn:both> <urn:p> \"red\"@en", [0, 0, 0, 0]),
        ];
        for (replacement, missing) in changes {
            let text = SOURCE.replacen("<urn:y> <urn:p> <urn:object>", replacement, 1);
            let r = graph().compare(text.as_bytes()).unwrap();
            assert!(!r.complete(6, 5));
            assert_eq!(r.missing, missing);
            assert_eq!(r.distinct, 4);
        }
        assert!(graph().compare(&b"bad\n"[..]).is_err());
        let unmatched = SOURCE.to_owned() + "<urn:no> <urn:p> <urn:both> .\n";
        let r = graph().compare(unmatched.as_bytes()).unwrap();
        assert_eq!(r.distinct, 5);
        assert!(!r.complete(7, 5));
    }

    #[test]
    fn incorrect_cardinality_or_incomplete_stream_cannot_pass() {
        let data = crate::tests::tiny([1, 3, 2, 1, 3]);
        for (d, n) in [([1, 2, 1, 3], 5), ([1, 2, 2, 2], 6)] {
            assert!(Graph::read(reader(&data), d, n).is_err());
        }
        assert!(Graph::read(reader(&data[..data.len() - 1]), [1, 2, 2, 2], 5).is_err());
        let duplicate = crate::tests::tiny([1, 1, 2, 1, 3]);
        assert!(Graph::read(reader(&duplicate), [1, 2, 2, 2], 5).is_err());
    }
}
