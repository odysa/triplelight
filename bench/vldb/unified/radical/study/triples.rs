//! Shared logical inputs for standalone layout comparisons.
#[path = "fixtures/mod.rs"]
mod fixtures;
use crate::contract::Triple;
use std::io::{self, Read};

pub fn load(shape: &str, input: &str) -> io::Result<Vec<Triple>> {
    if shape == "file" {
        read_spo(input)
    } else {
        Ok(synthetic(shape, input.parse().map_err(io::Error::other)?))
    }
}

fn synthetic(shape: &str, n: u64) -> Vec<Triple> {
    assert!(n > 0 && n % 16 == 0 && n <= 1 << 20);
    if let Some(case) = fixtures::Pattern::parse(shape) {
        return case.rows(n);
    }
    if shape == "cuts" {
        let m = n.isqrt();
        assert_eq!(m * m, n);
        let mut rows = Vec::with_capacity(n as usize);
        for s in 0..m {
            let begin = rows.len();
            for k in 0..m {
                rows.push([s, 1 + k % 4, 2 * k + u64::from(s >= k)]);
            }
            rows[begin..].sort_unstable();
        }
        return rows;
    }
    let m = n / 16;
    let d = m.isqrt();
    let mut rows = Vec::with_capacity(n as usize);
    for s in 0..m {
        let start = rows.len();
        for j in 0..16 {
            let private = 16 * (s + m) + j;
            let mixed = ((16 * s + j) * 1_000_003 + 97) % (1 << 20);
            let obj = match shape {
                "identical" => j,
                "cluster" if j < 14 => 16 * (s / 250) + j,
                "stripe" if j < 14 => 16 * (s % m.div_ceil(250)) + j,
                "cluster" | "stripe" => private,
                "pure" => 16 * (s % d) + j,
                "scar" if j >= 14 => private,
                "scar" => {
                    let shift = u64::from(s < d || s >= m - d);
                    16 * ((s + shift) % d) + j
                }
                "mix" if j % 2 == 0 => 16 * (s / d) + j,
                "mix" => 16 * (s % d) + j,
                "poly" => 16 * (s % (d + j)) + j,
                "five" => 16 * (s / 5) + j,
                "shift" => 16 * ((s + j) / 17) + j,
                "hub" if j < 2 => j,
                "hub" if j < 4 => 16 * (s % 128) + j,
                "hub" | "random" => mixed + 2048,
                "wide" => mixed + ((j % 2) << 63),
                _ => panic!("unknown synthetic graph"),
            };
            rows.push([s, 1 + j / 4, obj]);
        }
        rows[start..].sort_unstable();
    }
    rows
}

fn read_spo(path: &str) -> io::Result<Vec<Triple>> {
    let file = std::fs::File::open(path)?;
    let size = usize::try_from(file.metadata()?.len()).map_err(io::Error::other)?;
    if size % 24 != 0 {
        return Err(io::Error::other("bad SPO record size"));
    }
    let mut file = io::BufReader::new(file);
    let mut rows = Vec::with_capacity(size / 24);
    for _ in 0..size / 24 {
        let mut row = [0; 3];
        for id in &mut row {
            let mut item = [0; 8];
            file.read_exact(&mut item)?;
            *id = u64::from_le_bytes(item);
        }
        rows.push(row)
    }
    if !rows.is_sorted() {
        return Err(io::Error::other("unsorted SPO"));
    }
    Ok(rows)
}
