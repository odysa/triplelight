use oxigraph::model::{GraphName, Literal, NamedNode, Quad, Term};
use oxigraph::sparql::results::{
    QueryResultsFormat, QueryResultsParser, ReaderQueryResultsParserOutput,
};
use oxigraph::store::Store;
use std::error::Error;
use std::fs::{self, File};
use std::io::{BufRead, Read};
use std::path::Path;
use std::process::Command;

#[test]
fn read_only_owned_selects() -> Result<(), Box<dyn Error>> {
    let root = Path::new(env!("CARGO_TARGET_TMPDIR")).join(format!("owned-{}", std::process::id()));
    fs::create_dir_all(&root)?;
    let db = root.join("db");
    let subject = NamedNode::new("urn:s")?;
    let label = Literal::new_language_tagged_literal("café", "fr")?;
    {
        let store = Store::open(&db)?;
        store.insert(&Quad::new(
            subject.clone(),
            NamedNode::new("urn:label")?,
            label.clone(),
            GraphName::DefaultGraph,
        ))?;
        store.flush()?;
    }
    let answers = root.join("answers");
    let select = root.join("select.rq");
    let empty = root.join("empty.rq");
    fs::write(
        &select,
        "SELECT ?s ?label ?n ?absent WHERE {
        ?s <urn:label> ?label . VALUES ?n { 2 2 3 }
        OPTIONAL { ?s <urn:absent> ?absent }
    } ORDER BY ?n",
    )?;
    fs::write(&empty, "SELECT ?x WHERE { <urn:s> <urn:absent> ?x }")?;
    let binary = env!("CARGO_BIN_EXE_oxigraph-embedded-bench");
    let run = Command::new(binary)
        .env("TL_EXPORT_PIPE", "1")
        .arg(&db)
        .args(["owned", "5"])
        .arg(&answers)
        .arg(&select)
        .arg(&empty)
        .output()?;
    assert!(
        run.status.success(),
        "{}",
        String::from_utf8_lossy(&run.stderr)
    );
    let output = String::from_utf8(run.stdout)?;
    assert_eq!(output.lines().count(), 14);
    for (index, line) in output.lines().enumerate() {
        let fields = line
            .split_whitespace()
            .map(str::parse::<usize>)
            .collect::<Result<Vec<_>, _>>()?;
        assert_eq!(fields.len(), 5);
        assert_eq!(
            &fields[..3],
            &[index / 7, index % 7, if index < 7 { 3 } else { 0 }]
        );
    }
    assert_eq!(fs::read_dir(&answers)?.count(), 2);
    for index in 0..2 {
        let ReaderQueryResultsParserOutput::Solutions(solutions) =
            QueryResultsParser::from_format(QueryResultsFormat::Json)
                .for_reader(File::open(answers.join(format!("{index}-0.json")))?)?
        else {
            panic!("expected SELECT results")
        };
        if index == 1 {
            assert_eq!(solutions.variables()[0].as_str(), "x");
            assert_eq!(solutions.count(), 0);
            continue;
        }
        assert_eq!(solutions.variables().len(), 4);
        let rows = solutions.collect::<Result<Vec<_>, _>>()?;
        assert_eq!(rows.len(), 3);
        for (row, n) in rows.iter().zip([2_i64, 2, 3]) {
            assert_eq!(row.get("s"), Some(&Term::NamedNode(subject.clone())));
            assert_eq!(row.get("label"), Some(&Term::Literal(label.clone())));
            assert_eq!(row.get("n"), Some(&Term::Literal(Literal::from(n))));
            assert_eq!(row.get("absent"), None);
        }
    }
    let files = root.join("passes");
    let plain = Command::new(binary)
        .env_remove("TL_EXPORT_PIPE")
        .arg(&db)
        .args(["owned", "passes"])
        .arg(&files)
        .arg(&select)
        .arg(&empty)
        .output()?;
    assert!(
        plain.status.success(),
        "{}",
        String::from_utf8_lossy(&plain.stderr)
    );
    let timings = String::from_utf8(plain.stdout)?;
    assert_eq!(timings.lines().count(), 4);
    assert!(
        timings
            .lines()
            .all(|line| line.split_whitespace().count() == 5)
    );
    assert_eq!(fs::read_dir(&files)?.count(), 4);

    // Each frame must carry the exact UTF-8 bytes of the file protocol,
    // including the empty result schema. Numeric runs ignore the flag.
    let framed = root.join("framed");
    let pipe = Command::new(binary)
        .env("TL_EXPORT_PIPE", "1")
        .arg(&db)
        .args(["owned", "passes"])
        .arg(&framed)
        .arg(&select)
        .arg(&empty)
        .output()?;
    assert!(
        pipe.status.success(),
        "{}",
        String::from_utf8_lossy(&pipe.stderr)
    );
    assert_eq!(fs::read_dir(&framed)?.count(), 0);
    let mut rest = pipe.stdout.as_slice();
    let mut last = 0;
    for sweep in 0..2 {
        for (index, rows) in [3, 0].into_iter().enumerate() {
            let expected = fs::read(answers.join(format!("{index}-0.json")))?;
            assert_eq!(
                fs::read(files.join(format!("{index}-{sweep}.json")))?,
                expected
            );
            let mut line = String::new();
            rest.read_line(&mut line)?;
            assert_eq!(line, format!("BODY {}\n", expected.len()));
            let mut body = vec![0; expected.len()];
            rest.read_exact(&mut body)?;
            assert_eq!(body, expected);
            line.clear();
            rest.read_line(&mut line)?;
            let fields = line
                .split_whitespace()
                .map(str::parse::<usize>)
                .collect::<Result<Vec<_>, _>>()?;
            assert_eq!(fields.len(), 6);
            assert_eq!(&fields[..3], &[index, sweep, rows]);
            assert!(fields[5] >= last);
            last = fields[5] + fields[3];
        }
    }
    assert!(rest.is_empty());
    fs::write(&select, "ASK {}")?;
    let invalid = Command::new(binary)
        .arg(&db)
        .args(["owned", "5"])
        .arg(root.join("invalid"))
        .arg(&select)
        .output()?;
    assert!(!invalid.status.success());
    assert!(String::from_utf8(invalid.stderr)?.contains("SELECT required"));
    fs::remove_dir_all(root)?;
    Ok(())
}
