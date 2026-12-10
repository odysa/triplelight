//! Every term the N-Triples / N-Quads and Turtle / TriG readers emit is printed by `Display` as text that
//! `Term::from_str` accepts and prints back unchanged. The bulk build stores that text and the dictionary reads it
//! back with `Term::from_str`, so a term one side accepts and the other refuses is a build or read failure.
use triplelight_core::ntriples::{read_nquads, read_ntriples};
use triplelight_core::rdf::{GraphName, Quad, Term};
use triplelight_core::turtle::{read_trig, read_turtle};

fn round_trips(text: String) {
    let term: Term = text.parse().unwrap_or_else(|e| panic!("Term::from_str refuses {text:?}: {e}"));
    assert_eq!(term.to_string(), text, "not a fixed point");
}
fn check_quads(quads: &[Quad]) -> usize {
    for q in quads {
        round_trips(q.subject.to_string());
        round_trips(q.predicate.to_string());
        let object = q.object.to_string();
        assert_eq!(object.parse::<Term>().ok().as_ref(), Some(&q.object), "{object:?} parses to another term");
        round_trips(object);
        if !matches!(q.graph_name, GraphName::DefaultGraph) {
            round_trips(q.graph_name.to_string());
        }
    }
    quads.len()
}
/// Statements of an accepted document; `None` when the reader refuses it.
fn read(data: &[u8], format: &str) -> Option<Vec<Quad>> {
    let in_default = |t: triplelight_core::rdf::Triple| t.in_graph(GraphName::DefaultGraph);
    match format {
        "nt" => read_ntriples(data).map(|t| t.map(in_default)).collect::<Result<_, _>>().ok(),
        "nq" => read_nquads(data).collect::<Result<_, _>>().ok(),
        "ttl" => read_turtle(data).map(|t| t.map(in_default)).collect::<Result<_, _>>().ok(),
        "trig" => read_trig(data).collect::<Result<_, _>>().ok(),
        _ => unreachable!(),
    }
}

/// The W3C syntax suites, when `TL_RDF_TESTS` names an rdf-tests checkout. Refused (negative) files are skipped.
#[test]
fn w3c_suite_terms_round_trip() {
    let Some(root) = std::env::var_os("TL_RDF_TESTS") else { eprintln!("TL_RDF_TESTS not set; skipped"); return };
    let mut suites = vec![
        ("rdf/rdf11/rdf-n-triples", "nt"), ("rdf/rdf11/rdf-n-quads", "nq"), ("rdf/rdf11/rdf-turtle", "ttl"), ("rdf/rdf11/rdf-trig", "trig"),
    ];
    if cfg!(feature = "rdf-12") {
        suites.extend([("rdf/rdf12/rdf-n-triples/syntax", "nt"), ("rdf/rdf12/rdf-n-quads/syntax", "nq"), ("rdf/rdf12/rdf-turtle/syntax", "ttl")]);
    }
    let (mut files, mut terms) = (0, 0);
    for (dir, ext) in suites {
        let dir = std::path::Path::new(&root).join(dir);
        if !dir.is_dir() { assert!(!dir.starts_with("rdf/rdf11"), "{} missing", dir.display()); continue }
        for entry in std::fs::read_dir(&dir).unwrap() {
            let path = entry.unwrap().path();
            if path.extension().and_then(|e| e.to_str()) != Some(ext) { continue }
            let mut data = std::fs::read(&path).unwrap();
            if matches!(ext, "ttl" | "trig") {
                let base = format!("@base <http://www.w3.org/2013/TurtleTests/{}> .\n", path.file_name().unwrap().to_string_lossy());
                data = [base.into_bytes(), data].concat();
            }
            if let Some(quads) = read(&data, ext) {
                terms += check_quads(&quads);
                files += 1;
            }
        }
    }
    assert!(files > 300, "only {files} accepted suite files");
    eprintln!("W3C files: {files}, statements checked: {terms}");
}

#[test]
fn edge_terms_round_trip() {
    let docs = [
        // Blank node labels: dots inside are part of the label, trailing dots are not.
        "_:a..b <http://p> _:a.b .\n", "<http://s> <http://p> _:a..b .\n", "<http://s> <http://p> _:a.\n", "<http://s> <http://p> _:a.b.\n",
        "_:0 <http://p> _:a-b\u{00B7}c .\n", "_:_x <http://p> _:\u{00E9}t\u{00E9} .\n",
        // Escapes: control characters, NUL, quotes, backslash and astral characters come back escaped the same way.
        "<http://s> <http://p> \"\\u0000\" .\n", "<http://s> <http://p> \"a\\u0001\\u001F\\u007F\\uFFFE\\uFFFF b\" .\n",
        "<http://s> <http://p> \"\\t\\b\\n\\r\\f\\\"\\'\\\\\" .\n", "<http://s> <http://p> \"\\U0001F600\\u00e9\" .\n",
        // Language tags are lowercased by both; typed literals keep their lexical form.
        "<http://s> <http://p> \"x\"@EN-Us .\n", "<http://s> <http://p> \"x\"@zh-Hant-TW .\n", "<http://s> <http://p> \"x\"@x-private .\n",
        "<http://s> <http://p> \"01\"^^<http://www.w3.org/2001/XMLSchema#integer> .\n",
        "<http://s> <http://p> \"x\"^^<http://www.w3.org/2001/XMLSchema#string> .\n",
        // IRIs written with escapes.
        "<http://a\\u00E9> <http://p> <http://c\\U0001F600> .\n",
    ];
    for doc in docs {
        let quads = read(doc.as_bytes(), "nt").unwrap_or_else(|| panic!("reader refuses {doc:?}"));
        assert_eq!(check_quads(&quads), 1, "{doc:?}");
        let quads = read(doc.as_bytes(), "ttl").unwrap_or_else(|| panic!("Turtle reader refuses {doc:?}"));
        check_quads(&quads);
    }
}

#[test]
fn blank_node_labels_parse_as_the_reader_does() {
    let term = |s: &str| s.parse::<Term>().map(|t| t.to_string()).ok();
    assert_eq!(term("_:a..b").as_deref(), Some("_:a..b"));
    assert_eq!(term("_:a.b").as_deref(), Some("_:a.b"));
    // A trailing dot is not part of a label, so a lone term with one is refused, as before.
    assert_eq!(term("_:a."), None);
    assert_eq!(term("_:a.b."), None);
    assert_eq!(term("_:a.."), None);
    let quads = read(b"<http://s> <http://p> _:a.b.\n", "nt").unwrap();
    assert_eq!(quads[0].object.to_string(), "_:a.b");
}

/// The reader allows triple terms nested 63 deep (`MAX_TRIPLE_TERM_DEPTH`); `Term::from_str` spends two of its 128
/// recursion steps per level. A change to either limit that breaks the round trip fails here.
#[cfg(feature = "rdf-12")]
#[test]
fn deepest_triple_term_round_trips_and_one_deeper_is_refused() {
    let nested = |depth: usize| {
        format!("<http://s> <http://p> {}<http://o>{} .\n", "<<( <http://s> <http://p> ".repeat(depth), " )>>".repeat(depth))
    };
    let quads = read(nested(63).as_bytes(), "nt").expect("63 levels are accepted");
    check_quads(&quads);
    assert!(read(nested(64).as_bytes(), "nt").is_none(), "64 levels are refused");
}
