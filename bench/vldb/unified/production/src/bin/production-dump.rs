use std::{env, fs::File, io, process::ExitCode};

fn main() -> io::Result<ExitCode> {
    let args: Vec<_> = env::args_os().collect();
    if args.len() != 4 || !matches!(args[1].to_str(), Some("A" | "B" | "C")) {
        eprintln!("usage: production-dump A|B|C BASE OUTPUT");
        return Ok(ExitCode::from(2));
    }
    let mut out = File::create_new(&args[3])?;
    let receipt = production::dump(args[1].as_encoded_bytes()[0], &args[2], &mut out)?;
    out.sync_all()?;
    println!("{receipt}");
    Ok(ExitCode::SUCCESS)
}
