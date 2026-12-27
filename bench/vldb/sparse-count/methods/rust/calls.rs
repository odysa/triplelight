//! Native query clock. Consume and serialize the full answer before sending it.
//! The parent checks each reply before the next query can start.
use std::env;
use std::error::Error;
use std::fs;
use std::io::{self, Read, Write};
use std::path::Path;
use std::time::Instant;

pub type Result<T> = std::result::Result<T, Box<dyn Error>>;

pub fn run<T>(
    open: impl FnOnce(&Path) -> Result<T>,
    query: impl Fn(&T, &str) -> Result<Vec<u8>>,
) -> Result<()> {
    let args: Vec<_> = env::args().skip(1).collect();
    let [store, gate, paths @ ..] = &args[..] else {
        return Err("need path, count gate and 15 query files".into());
    };
    if paths.len() != 15 || !Path::new(store).join("CURRENT").is_file() {
        return Err("query panel or database image missing".into());
    }
    let queries = paths
        .iter()
        .map(fs::read_to_string)
        .collect::<io::Result<Vec<_>>>()?;
    let mut output = io::stdout().lock();
    let mut input = io::stdin().lock();
    let clock = Instant::now();
    let db = open(Path::new(store))?;
    writeln!(output, "ready {}", clock.elapsed().as_nanos())?;
    output.flush()?;
    let order = std::iter::once(gate)
        .chain(queries.iter())
        .chain(queries.iter());
    for (i, text) in order.enumerate() {
        let start = clock.elapsed().as_nanos();
        let body = query(&db, text)?;
        let end = clock.elapsed().as_nanos();
        writeln!(output, "reply {i} {start} {end} {}", body.len())?;
        output.write_all(&body)?;
        output.write_all(b"\n")?;
        output.flush()?;
        let mut ack = [0_u8; 1];
        input.read_exact(&mut ack)?;
        if ack != [b'+'] {
            return Err("controller withheld admission".into());
        }
    }
    drop(db);
    writeln!(output, "closed {}", clock.elapsed().as_nanos())?;
    output.flush()?;
    Ok(())
}
