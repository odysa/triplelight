#![forbid(unsafe_code)]
//! Bounded lane worker. A caller supplies canonical little-endian field words.
//! All failures terminate the stream and invalidate the enclosing generation.
mod buckets;
mod index;
mod plan;
#[cfg(test)]
mod tests;
mod walk;

use index::{Access, Raw, limit};
use std::io::{self, Read, Write};

fn integer(input: &mut impl Read) -> io::Result<u64> {
    let mut b = [0u8; 8];
    input.read_exact(&mut b)?;
    Ok(u64::from_le_bytes(b))
}
fn array(input: &mut impl Read, count: usize) -> io::Result<Vec<u64>> {
    (0..count).map(|_| integer(input)).collect()
}

fn main() -> io::Result<()> {
    assert_eq!(usize::BITS, 64);
    let op = std::env::args()
        .nth(1)
        .expect("use weave, adaptive, audit or point");
    let build = matches!(op.as_str(), "weave" | "adaptive");
    assert!(build || matches!(op.as_str(), "audit" | "point"));
    let mut input = io::BufReader::new(io::stdin().lock());
    let mut out = io::BufWriter::new(io::stdout().lock());
    loop {
        let n = integer(&mut input)? as usize;
        if n == 0 {
            break;
        }
        let b = integer(&mut input)? as usize;
        let off = integer(&mut input)? as usize;
        let words = integer(&mut input)? as usize;
        let slot = integer(&mut input)? as usize;
        assert!((9..=19).contains(&b) && n <= 1 << b);
        assert!(off % 8 == 0 && words <= limit(n) && (!build || words == 0));
        let data = array(&mut input, (n * b).div_ceil(64))?;
        let raw = Raw::new(&data, b, n);
        let mut stats = [0u64; 14];
        let code = if build {
            let _ = raw.inverse();
            plan::build(&raw, op == "adaptive")
        } else {
            array(&mut input, words)?
        };
        let a = Access::open(n, &code);
        stats[0] = code.len() as u64;
        stats[1] = a.step() as u64;
        stats[2] = a.count() as u64;
        stats[3] = if code.is_empty() {
            0
        } else {
            code[1] as u32 as u64
        };
        if op == "audit" {
            let truth = raw.inverse();
            let c = plan::recheck(&raw, &code, &a, off, b);
            let (touched, probes, sum) = walk::cross(&raw, &a, &truth);
            assert_eq!(touched, c.groups);
            stats[4..].copy_from_slice(&[
                c.groups as u64,
                c.worst as u64,
                c.fields,
                c.trusted,
                c.pages4,
                c.pages16,
                c.max4 as u64,
                c.max16 as u64,
                probes as u64,
                sum as u64,
            ]);
        } else if op == "point" {
            // For fully admitted immutable image/index pairs only.
            let (at, w) = walk::invert(&raw, &a, slot, true, |_, _| {});
            stats[4] = at as u64;
            stats[5] = w as u64;
        }
        for v in stats {
            out.write_all(&v.to_le_bytes())?;
        }
        if build {
            for v in code {
                out.write_all(&v.to_le_bytes())?;
            }
        }
        out.flush()?;
    }
    assert_eq!(input.read(&mut [0u8; 1])?, 0);
    Ok(())
}
