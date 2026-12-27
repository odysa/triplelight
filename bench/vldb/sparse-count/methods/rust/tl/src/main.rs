#[path = "../../calls.rs"]
mod calls;

use std::thread;
use std::time::Duration;
use triplelight::embedded::Database;

fn main() -> calls::Result<()> {
    calls::run(
        |path| {
            let store = Database::open(path)?;
            while !store.stats_ready() {
                thread::sleep(Duration::from_millis(10));
            }
            Ok(store)
        },
        |store, sparql| Ok(store.query_json(sparql)?.into_bytes()),
    )
}
