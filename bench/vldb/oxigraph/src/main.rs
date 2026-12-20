//! Embedded Oxigraph comparator for bench/vldb/modes.py's owned SELECT mode.
use oxigraph::sparql::results::{QueryResultsFormat, QueryResultsSerializer};
use oxigraph::sparql::{QueryResults, QuerySolution, SparqlEvaluator, Variable};
use oxigraph::store::Store;
use std::collections::HashSet;
use std::error::Error;
use std::fs::{self, File};
use std::hash::{DefaultHasher, Hash, Hasher};
use std::hint::black_box;
use std::io::{BufWriter, Write};
use std::path::Path;
use std::time::Instant;

#[cfg(target_os = "linux")]
#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;

struct Answer {
    variables: Vec<Variable>,
    rows: Vec<QuerySolution>,
}

impl Answer {
    fn query(store: &Store, text: &str) -> Result<Self, Box<dyn Error>> {
        let QueryResults::Solutions(solutions) = SparqlEvaluator::new()
            .parse_query(text)?
            .on_store(store)
            .execute()?
        else {
            return Err("SELECT required".into());
        };
        // Preserve even an empty result's schema. Each QuerySolution owns its
        // values, so collecting the iterator materializes every bound term.
        let variables = solutions.variables().to_vec();
        let rows = solutions.collect::<Result<Vec<_>, _>>()?;
        for row in &rows {
            black_box(row.values());
        }
        Ok(Self { variables, rows })
    }

    // Same within-process guard as TripleLight's embedded_bench. The portable
    // comparison is run_queries.canonical on the complete exported answer.
    fn fingerprint(&self) -> u64 {
        let mut hash = DefaultHasher::new();
        self.variables.hash(&mut hash);
        self.rows.len().hash(&mut hash);
        for row in &self.rows {
            row.values().hash(&mut hash);
        }
        hash.finish()
    }

    fn export(&self, path: &Path) -> std::io::Result<()> {
        let mut serializer = QueryResultsSerializer::from_format(QueryResultsFormat::Json)
            .serialize_solutions_to_writer(
                BufWriter::new(File::create_new(path)?),
                self.variables.clone(),
            )?;
        for row in &self.rows {
            serializer.serialize(row)?;
        }
        serializer.finish()?.flush()
    }
}

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = std::env::args().collect();
    let [_, store, mode, runs, output, files @ ..] = args.as_slice() else {
        return Err("usage: oxigraph-embedded-bench STORE owned RUNS OUTPUT QUERY.rq ...".into());
    };
    let runs = runs.parse::<usize>()?;
    if mode != "owned" || runs == 0 || files.is_empty() {
        return Err("need owned mode, positive sample count and at least one SELECT".into());
    }
    let samples = runs.checked_add(2).ok_or("too many samples")?;
    let started = Instant::now();
    let store = Store::open_read_only(store)?;
    eprintln!("Oxigraph read-only open in {:?}", started.elapsed());
    let output = Path::new(output);
    fs::create_dir(output)?;

    for (index, file) in files.iter().enumerate() {
        let text = fs::read_to_string(file)?;
        let mut seen = HashSet::new();
        for sample in 0..samples {
            let start = Instant::now();
            let answer = Answer::query(&store, &text)?;
            let count = answer.rows.len();
            let ns = start.elapsed().as_nanos();

            if seen.insert(answer.fingerprint()) {
                answer.export(&output.join(format!("{index}-{sample}.json")))?;
            }
            let before_drop = Instant::now();
            drop(answer);
            let drop_ns = before_drop.elapsed().as_nanos();
            println!("{index} {sample} {count} {ns} {drop_ns}");
        }
    }
    Ok(())
}
