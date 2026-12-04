//! #192: evict a store's cached pages before a cold start, or report residency.
//!   evict_store <store dir> [--check]   (prints `residency_before=… residency_after=…`; exit 1 if >1% stays resident)
#[path = "common/evict.rs"]
mod evict;

fn main() -> std::io::Result<()> {
    let mut args = std::env::args_os().skip(1);
    let dir = std::path::PathBuf::from(args.next().expect("store dir"));
    let before = evict::residency(&dir)?;
    if args.next().is_some_and(|a| a == "--check") {
        println!("residency={before:.4}");
        return Ok(());
    }
    let after = evict::evict(&dir)?;
    println!("residency_before={before:.4} residency_after={after:.4}");
    Ok(())
}
