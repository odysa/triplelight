use std::time::Instant;
use triplelight::embedded::Database;
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut args = std::env::args().skip(1);
    let db = Database::in_memory();
    db.load(args.next().unwrap())?;
    let loading = Instant::now();
    while !db.stats_ready() {
        if loading.elapsed().as_secs() >= 300 {
            return Err("statistics timeout".into());
        }
        std::thread::sleep(std::time::Duration::from_millis(10));
    }
    let passes: usize = args.next().unwrap().parse()?;
    let queries: Vec<_> = args.collect();
    for _ in 0..passes {
        for q in &queries {
            let start = Instant::now();
            let answer = db.query_json(q)?;
            println!("{}\t{}", start.elapsed().as_nanos(), answer);
        }
    }
    Ok(())
}
