//! Small standalone program for the shared interval experiment.
#[path = "lanes/mod.rs"]
mod lanes;
use lanes::{Image, Search};
use std::{
    fs::{self, File, OpenOptions},
    io::{self, Read, Write},
};

fn invalid(message: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidInput, message)
}

fn source<T, const W: usize>(path: &str, decode: impl Fn([u8; W]) -> T) -> io::Result<Vec<T>> {
    let mut file = File::open(path)?;
    let bytes = file.metadata()?.len() as usize;
    if bytes % W != 0 || bytes / W > lanes::LIMIT {
        return Err(invalid("invalid input size"));
    }
    let mut data = Vec::with_capacity(bytes / W);
    for _ in 0..bytes / W {
        let mut word = [0; W];
        file.read_exact(&mut word)?;
        data.push(decode(word));
    }
    if file.read(&mut [0])? != 0 {
        return Err(invalid("input changed during read"));
    }
    Ok(data)
}

fn prepare(args: &[String]) -> io::Result<Option<Image>> {
    let [permutation, profile, path, cap, policy] = args else {
        return Err(invalid("PERMUTATION FORECAST NEW_IMAGE VECTOR_CAP POLICY"));
    };
    let cap = cap.parse().map_err(|_| invalid("invalid vector cap"))?;
    let p = source(permutation, u32::from_le_bytes)?;
    let mass = source(profile, |word: [u8; 8]| {
        [
            u32::from_le_bytes(word[..4].try_into().unwrap()),
            u32::from_le_bytes(word[4..].try_into().unwrap()),
        ]
    })?;
    let mut search = Search::price(&p, &mass)?;
    let selected = search.choose(&p, cap, policy)?;
    println!("mode={policy} cap={cap} inputs={}", 12 * p.len());
    search.report(p.len(), selected.as_ref());
    drop(search);
    let Some(plan) = selected else {
        return Ok(None);
    };
    let forecast = plan.score();
    let (built, bill) = Image::build(&p, plan);
    let mut out = OpenOptions::new().write(true).create_new(true).open(path)?;
    out.write_all(&built.encode())?;
    out.flush()?;
    drop(out);
    drop(built);
    let bytes = fs::read(path)?;
    let opened = Image::open(&bytes, cap)?;
    drop(bytes);
    let verified = opened.validate(&p, &mass, forecast)?;
    opened.report();
    println!("forecast={forecast} setup_reads={} rewritten={} build_scratch={} verification_reads={verified} evidence_reads={}",bill.reads,bill.changes,bill.scratch,12*p.len());
    Ok(Some(opened))
}

fn main() -> io::Result<()> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let Some(image) = prepare(&args)? else {
        println!("ready=no");
        return Ok(());
    };
    println!("ready=yes");
    io::stdout().flush()?;
    let mut input = io::stdin().lock();
    let mut record = [0; 9];
    let (mut calls, mut reads) = ([0u64; 2], [0u64; 2]);
    while input.read(&mut record[..1])? != 0 {
        input.read_exact(&mut record[1..])?;
        let x = u32::from_le_bytes(record[..4].try_into().unwrap()) as usize;
        let y = u32::from_le_bytes(record[4..8].try_into().unwrap()) as usize;
        let role = record[8] as usize;
        if role > 1 || calls[role] == u32::MAX as u64 {
            return Err(invalid("bad request or excessive calls"));
        }
        if image.lookup(x, role == 1, &mut reads[role])? != y {
            return Err(invalid("wrong mapping"));
        }
        calls[role] += 1;
    }
    println!(
        "forward={} backward={} forward_reads={} backward_reads={}",
        calls[0], calls[1], reads[0], reads[1]
    );
    Ok(())
}
