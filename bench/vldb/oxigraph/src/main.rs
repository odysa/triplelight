//! Embedded Oxigraph comparator for bench/vldb/modes.py's owned SELECT mode.
#[path = "../../passes.rs"]
mod passes;

use oxigraph::sparql::results::{QueryResultsFormat, QueryResultsSerializer};
use oxigraph::sparql::{QueryResults, QuerySolution, SparqlEvaluator, Variable};
use oxigraph::store::Store;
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

    fn write_json(&self, writer: impl Write) -> std::io::Result<()> {
        let mut serializer = QueryResultsSerializer::from_format(QueryResultsFormat::Json)
            .serialize_solutions_to_writer(writer, self.variables.clone())?;
        for row in &self.rows {
            serializer.serialize(row)?;
        }
        serializer.finish()?.flush()
    }
}

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = std::env::args().collect();
    let [_, store, mode, runs, output, files @ ..] = args.as_slice() else {
        return Err(
            "usage: oxigraph-embedded-bench STORE owned RUNS|passes OUTPUT QUERY.rq ...".into(),
        );
    };
    if mode != "owned" {
        return Err("need owned mode".into());
    }
    let schedule = passes::Passes::new(files, runs)?;
    let started = Instant::now();
    let store = Store::open_read_only(store)?;
    eprintln!("Oxigraph read-only open in {:?}", started.elapsed());
    let output = Path::new(output);
    fs::create_dir(output)?;

    schedule.run(
        output,
        |text| {
            let answer = Answer::query(&store, text)?;
            let count = answer.rows.len();
            Ok((answer, count))
        },
        Answer::fingerprint,
        |answer, path| {
            if runs == "passes" && std::env::var("TL_EXPORT_PIPE").as_deref() == Ok("1") {
                let mut body = Vec::new();
                answer.write_json(&mut body)?;
                let mut sink = std::io::stdout().lock();
                writeln!(sink, "BODY {}", body.len())?;
                sink.write_all(&body)?;
                sink.flush()?;
            } else {
                answer.write_json(BufWriter::new(File::create_new(path)?))?;
            }
            Ok(())
        },
    )
}
