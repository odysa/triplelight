use oxigraph::model::{GraphName, Literal, NamedNode, Quad, Term};
use oxigraph::sparql::results::{
    QueryResultsFormat, QueryResultsParser, ReaderQueryResultsParserOutput,
};
use oxigraph::store::Store;
use std::error::Error;
use std::fs::{self, File};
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
