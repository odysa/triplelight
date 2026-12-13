//! Untimed development score for the opt-in #174 access-path candidate.
//! Usage: cargo run --release --example task174_selector -- STORE QUERY.rq...
use std::error::Error;
use triplelight::exec::{plan_trace, query_with, Options, QueryResult};
use triplelight::opt::Stats;
use triplelight::storage::{wide_tables::BuildOptions, DiskSnapshot};

fn bag(result: QueryResult) -> Vec<String> {
    match result {
        QueryResult::Solutions { rows, .. } => {
            let mut bag: Vec<_> = rows.into_iter().map(|row| format!("{row:?}")).collect();
            bag.sort_unstable();
            bag
        }
        other => vec![format!("{other:?}")],
    }
}

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = std::env::args().collect();
    if args.len() < 3 { return Err("usage: task174_selector STORE QUERY.rq...".into()) }
    let snap = DiskSnapshot::open(&args[1])?;
    let (wide, source) = snap.with_tables(BuildOptions::default(), false)?;
    let stats = Stats::from_snapshot(&wide)?;
    let index = Options { stats: Some(&stats), ..Options::default() };
    let auto = Options { stats: Some(&stats), auto_wide_tables: true, ..Options::default() };
    println!("table_source\t{source:?}");
    for file in &args[2..] {
        let query = std::fs::read_to_string(file)?;
        let expected = bag(query_with(&wide, &query, &index)?);
        let observed = bag(query_with(&wide, &query, &auto)?);
        println!("case\t{file}\tanswer_match={}\trows={}", expected == observed, observed.len());
        if expected != observed { return Err(format!("answer mismatch: {file}").into()) }
        println!("{}", plan_trace::explain(&wide, &query, &auto)?);
    }
    Ok(())
}
