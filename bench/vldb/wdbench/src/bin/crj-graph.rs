//! Export the exact neighbor order of a tiny generated graph for private
//! replay. Never commit this file's output or run the export during timing.
use std::collections::BTreeSet;
use std::error::Error;
use std::io::{self, Write};
use triplelight::model::Perm;
use triplelight::rdf::NamedNode;
use triplelight::storage::{Dictionary, DiskSnapshot, Snapshot};

fn main() -> Result<(), Box<dyn Error>> {
    let mut args = std::env::args().skip(1);
    let graph = DiskSnapshot::open(args.next().ok_or("missing store")?)?;
    let iri = NamedNode::new(args.next().ok_or("missing predicate")?)?;
    if args.next().is_some() || graph.count(Perm::Spo, &[])? > 100_000 {
        return Err("use crj-graph STORE IRI on a graph of at most 100,000 triples".into());
    }
    let predicate = graph.lookup(&iri.into())?;
    let mut nodes = BTreeSet::new();
    let mut edges = Vec::new();
    for batch in graph.scan(Perm::Pso, &[]) {
        let batch = batch?;
        let [p, s, o] = &batch.cols;
        for i in 0..batch.len() {
            nodes.insert(s[i].0);
            nodes.insert(o[i].0);
            if Some(p[i]) == predicate {
                edges.push([s[i].0, o[i].0]);
            }
        }
    }
    let nodes: Vec<_> = nodes.into_iter().collect();
    writeln!(
        io::stdout().lock(),
        "{{\"nodes\":{nodes:?},\"edges\":{edges:?},\"predicate_known\":{}}}",
        predicate.is_some()
    )?;
    Ok(())
}
