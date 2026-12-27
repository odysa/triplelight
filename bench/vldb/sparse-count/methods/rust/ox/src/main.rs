#[path = "../../calls.rs"]
mod calls;

use oxigraph::sparql::results::{QueryResultsFormat, QueryResultsSerializer};
use oxigraph::sparql::{QueryResults, SparqlEvaluator};
use oxigraph::store::Store;

fn query(store: &Store, text: &str) -> calls::Result<Vec<u8>> {
    let QueryResults::Solutions(solutions) = SparqlEvaluator::new()
        .parse_query(text)?
        .on_store(store)
        .execute()?
    else {
        return Err("SELECT required".into());
    };
    let mut writer = QueryResultsSerializer::from_format(QueryResultsFormat::Json)
        .serialize_solutions_to_writer(Vec::new(), solutions.variables().to_vec())?;
    for result in solutions {
        writer.serialize(&result?)?;
    }
    Ok(writer.finish()?)
}

fn main() -> calls::Result<()> {
    calls::run(|path| Ok(Store::open_read_only(path)?), query)
}
