use std::fs::{self, File};
use std::hint::black_box;
use std::io::{BufWriter, Write};
use std::time::Instant;
const WIDTH: usize = 256;
struct Graph {
    rows: Vec<(u32, u32)>,
    to: Vec<u32>,
    rhs: Vec<u32>,
    left: Vec<(u32, u32)>,
}
impl Graph {
    fn load(path: &str) -> Self {
        let raw = fs::read(path).unwrap();
        let mut it = raw
            .chunks_exact(4)
            .map(|x| u32::from_le_bytes(x.try_into().unwrap()));
        assert_eq!(raw.len() % 4, 0);
        let mut left = Vec::new();
        while let Some(k) = it.next() {
            if k == 0 {
                break;
            }
            left.push((k, it.next().unwrap()));
        }
        let mut rhs = Vec::new();
        while let Some(k) = it.next() {
            if k == 0 {
                break;
            }
            rhs.resize(k as usize + 1, 0);
            rhs[k as usize] = it.next().unwrap();
        }
        let mut rows = Vec::new();
        let mut to = Vec::new();
        while let Some(k) = it.next() {
            let n = it.next().unwrap();
            assert!(n > 0);
            rows.push((k, u32::try_from(to.len()).unwrap()));
            to.extend(it.by_ref().take(n as usize));
        }
        rows.push((u32::MAX, u32::try_from(to.len()).unwrap()));
        assert!(rows.windows(2).all(|p| p[0].0 < p[1].0));
        assert!(left.windows(2).all(|p| p[0].0 < p[1].0));
        Self {
            rows,
            to,
            rhs,
            left,
        }
    }
    fn base(&self, i: usize) -> u32 {
        self.rows[i + 1].1 - self.rows[i].1
    }
    fn weight(&self, i: usize) -> u32 {
        let mut n = 0u32;
        for &v in &self.to[self.rows[i].1 as usize..self.rows[i + 1].1 as usize] {
            n = n
                .checked_add(self.rhs.get(v as usize).copied().unwrap_or(0))
                .unwrap();
        }
        n
    }
    fn execute(&self, mut value: impl FnMut(usize) -> u32, mut emit: impl FnMut(u32, u64)) {
        let mut outer = self.left.as_slice();
        for (i, &(s, _)) in self.rows[..self.rows.len() - 1].iter().enumerate() {
            while outer.first().is_some_and(|p| p.0 < s) {
                outer = &outer[1..];
            }
            let w = value(i);
            if let Some(&(k, d)) = outer.first()
                && k == s
                && w != 0
            {
                emit(s, u64::from(w) * u64::from(d));
            }
        }
    }
}
fn put(out: &mut Vec<u8>, mut w: u32) {
    while w >= 128 {
        out.push((w as u8) | 128);
        w >>= 7;
    }
    out.push(w as u8)
}
fn take(input: &mut &[u8]) -> u32 {
    let mut ans = 0;
    for shift in (0..=28).step_by(7) {
        let b = input[0];
        *input = &input[1..];
        ans |= u32::from(b & 127) << shift;
        if b < 128 {
            return ans;
        }
    }
    panic!()
}
fn build(g: &Graph) -> (Vec<u8>, [usize; 3], usize) {
    let mut out = Vec::new();
    let mut kinds = [0; 3];
    let mut exceptions = 0;
    let mut wide = Vec::with_capacity(WIDTH * 6);
    let mut sparse = Vec::with_capacity(WIDTH * 6);
    for start in (0..g.rows.len() - 1).step_by(WIDTH) {
        let mut nibbles = [0u8; 128];
        wide.clear();
        sparse.clear();
        let mut count = 0;
        let mut overflow = 0;
        for i in start..(start + WIDTH).min(g.rows.len() - 1) {
            let w = g.weight(i);
            let j = i - start;
            if w != g.base(i) {
                exceptions += 1;
                count += 1;
                sparse.push(j as u8);
                put(&mut sparse, w);
            }
            if w < 16 {
                nibbles[j / 2] |= (w as u8) << (4 * (j % 2));
            } else {
                overflow += 1;
                wide.push(j as u8);
                put(&mut wide, w);
            }
        }
        // 0..=127 sparse counts. Dense starts at 128, extended with an
        // additional byte for 127..=256 patches.
        if count < 128 && sparse.len() <= 128 + wide.len() {
            kinds[usize::from(count != 0)] += 1;
            out.push(count as u8);
            out.extend_from_slice(&sparse);
        } else {
            kinds[2] += 1;
            out.push(128 + overflow.min(127) as u8);
            if overflow >= 127 {
                out.push((overflow - 127) as u8);
            }
            out.extend(nibbles);
            out.extend_from_slice(&wide);
        }
    }
    (out, kinds, exceptions)
}
fn run(g: &Graph, encoded: &[u8], raw: &[u32], mode: u8, emit: impl FnMut(u32, u64)) {
    match mode {
        0 => g.execute(|i| g.weight(i), emit),
        1 => g.execute(|i| raw[i], emit),
        2 => {
            let mut data = encoded;
            let mut scratch = [0u32; WIDTH];
            g.execute(
                |i| {
                    if i % WIDTH == 0 {
                        let header = data[0];
                        data = &data[1..];
                        let mut n = (header & 127) as usize;
                        if header < 128 {
                            let count = (g.rows.len() - 1 - i).min(WIDTH);
                            for (w, row) in scratch[..count]
                                .iter_mut()
                                .zip(g.rows[i..=i + count].windows(2))
                            {
                                *w = row[1].1 - row[0].1;
                            }
                        } else {
                            if n == 127 {
                                n += data[0] as usize;
                                data = &data[1..];
                            }
                            let (values, rest) = data.split_at(WIDTH / 2);
                            data = rest;
                            for (p, &byte) in scratch.chunks_exact_mut(2).zip(values) {
                                p[0] = u32::from(byte & 15);
                                p[1] = u32::from(byte >> 4);
                            }
                        }
                        for _ in 0..n {
                            let j = data[0];
                            data = &data[1..];
                            scratch[j as usize] = take(&mut data);
                        }
                    }
                    scratch[i % WIDTH]
                },
                emit,
            );
            assert!(data.is_empty());
        }
        _ => panic!(),
    }
}
fn main() {
    let key = std::env::args().nth(1).unwrap();
    let g = Graph::load(&format!("{key}.bin"));
    let start = Instant::now();
    let (encoded, kinds, exc) = build(&g);
    let ns = start.elapsed().as_nanos();
    fs::write(format!("{key}.lift"), &encoded).unwrap();
    let start = Instant::now();
    let raw: Vec<_> = (0..g.rows.len() - 1).map(|i| g.weight(i)).collect();
    let raw_ns = start.elapsed().as_nanos();
    eprintln!(
        "rows={} edges={} rhs={} exc={exc} kinds={kinds:?} packed={} packed_ns={ns} raw_ns={raw_ns}",
        raw.len(),
        g.to.len(),
        g.rhs.len(),
        encoded.len()
    );
    let mut file = BufWriter::new(File::create(format!("{key}.ans")).unwrap());
    let mut refrows = Vec::new();
    run(&g, &encoded, &raw, 0, |s, n| refrows.push((s, n)));
    for mode in [1, 2] {
        let mut at = 0;
        run(&g, &encoded, &raw, mode, |s, n| {
            assert_eq!(refrows[at], (s, n));
            at += 1;
            if mode == 2 {
                file.write_all(&s.to_le_bytes()).unwrap();
                file.write_all(&n.to_le_bytes()).unwrap();
            }
        });
        assert_eq!(at, refrows.len());
    }
    file.flush().unwrap();
    let total = refrows.iter().map(|p| p.1).sum::<u64>();
    let rows = refrows.len();
    drop(refrows);
    for (r, order) in [
        [0, 1, 2],
        [2, 1, 0],
        [1, 0, 2],
        [2, 0, 1],
        [0, 2, 1],
        [1, 2, 0],
    ]
    .into_iter()
    .enumerate()
    {
        for mode in order {
            let mut count = 0;
            let mut sum = 0;
            let mut hash = 0u64;
            let t = Instant::now();
            run(
                black_box(&g),
                black_box(&encoded),
                black_box(&raw),
                mode,
                |s, n| {
                    count += 1;
                    sum += n;
                    hash = hash.rotate_left(7) ^ u64::from(s) ^ n;
                },
            );
            let time = t.elapsed().as_nanos();
            assert_eq!((count, sum), (rows, total));
            println!("{key}\t{r}\t{mode}\t{time}\t{count}\t{sum}\t{hash}");
        }
    }
}
