//! Synthetic SPO generator and independent ordered filter. No relation or
//! query code is linked. All streams are fixed-width little-endian u64.
use std::{
    env,
    fs::File,
    io::{self, BufReader, BufWriter, Read, Write},
};

fn invalid() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidInput, "expected a supported fixture and valid dimensions")
}

fn mix(mut x: u64) -> u64 {
    x ^= x >> 30;
    x = x.wrapping_mul(0xbf58_476d_1ce4_e5b9);
    x ^= x >> 27;
    x = x.wrapping_mul(0x94d0_49bb_1331_11eb);
    x ^ (x >> 31)
}

fn generate(out: &mut impl Write, mode: &str, n: u64, k: u64, p: u64, o: u64) -> io::Result<()> {
    let m = n / 2;
    if !n.is_multiple_of(2) || !(1..=1_500_000_000).contains(&m) || k > m
        || p < 4096 || p > u64::MAX - 4096 {
        return Err(invalid());
    }
    let step = match mode {
        "dense" | "spread" => 1,
        "wide" => 1 << 29,
        _ => return Err(invalid()),
    };
    for i in 0..m {
        let s = (1 << 60) + step * i;
        let selected = if mode == "dense" { i < k } else { ((i + 1) * k / m) != i * k / m };
        let (p0, o0) = if selected {
            (p, o)
        } else {
            (p - 1 - mix(i) % 4096, (1 << 60) + mix(i + m) % (m / 6 + 1))
        };
        let p1 = p + 1 + mix(i + 2*m) % 4096;
        let o1 = (3 << 60) + mix(i + 3*m) % (m / 3 + 1);
        for x in [s,p0,o0,s,p1,o1] {
            out.write_all(&x.to_le_bytes())?;
        }
    }
    Ok(())
}

fn rows(mut stream: impl Read, mut accept: impl FnMut([u64;3]) -> io::Result<()>) -> io::Result<()> {
    let mut buf = [0u8; 24];
    let mut previous = None;
    while stream.read(&mut buf[..1])? == 1 {
        stream.read_exact(&mut buf[1..])?;
        let row = std::array::from_fn(|i| u64::from_le_bytes(buf[8*i..][..8].try_into().unwrap()));
        if previous.is_some_and(|r| r >= row) { return Err(invalid()); }
        previous = Some(row);
        accept(row)?;
    }
    previous.ok_or_else(invalid).map(drop)
}

fn main() -> io::Result<()> {
    let args = env::args().skip(1).collect::<Vec<_>>();
    let number = |s: &String| s.parse::<u64>().map_err(|_| invalid());
    let mut out = BufWriter::with_capacity(1 << 20, io::stdout().lock());
    match args.as_slice() {
        [cmd, mode, n, k, p, o] if cmd == "generate" =>
            generate(&mut out,mode,number(n)?,number(k)?,number(p)?,number(o)?)?,
        [cmd, file, p, o] if cmd == "select" => {
            let pair = [number(p)?, number(o)?];
            rows(BufReader::with_capacity(1 << 20, File::open(file)?), |[s,p,o]| {
                if [p,o] == pair { out.write_all(&s.to_le_bytes())?; }
                Ok(())
            })?;
        }
        [cmd] if cmd == "largest-pos" => {
            let mut best = (0, [0u64; 2]);
            let mut key = [0u64; 2];
            let mut n = 0;
            rows(BufReader::with_capacity(1 << 20, io::stdin().lock()), |[p,o,_]| {
                if [p,o] != key { key=[p,o]; n=0; }
                n+=1;
                if n > best.0 { best=(n,key); }
                Ok(())
            })?;
            writeln!(out, "{} {} {}",best.0,best.1[0],best.1[1])?;
        }
        _ => return Err(invalid()),
    }
    out.flush()
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn cardinality_and_order() {
        for mode in ["dense","spread","wide"] {
            for k in [0,1,3,126,127] {
                let mut buf = Vec::new();
                generate(&mut buf,mode,254,k,5000,6000).unwrap();
                assert_eq!(buf.len(),254*24);
                let mut hits = 0;
                rows(buf.as_slice(), |[_,p,o]| {
                    hits += u64::from(p==5000 && o==6000);
                    Ok(())
                }).unwrap();
                assert_eq!(k,hits);
                assert!(rows(&buf[..buf.len()-1], |_| Ok(())).is_err());
            }
        }
    }
}
