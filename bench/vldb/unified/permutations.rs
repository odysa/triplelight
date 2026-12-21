//! Experimental reference, separate from the production format. Identical
//! restarted front coding for one, three or six fully independent orders.
use crate::contract::{Index, Order, Size, Triple, Work, ORDERS};
use std::io::{self, Read, Write};

const PAGE: usize = 128;
const MAGIC: &[u8; 7] = b"TLCTRL1";
const KIND: [usize; 6] = [0, 3, 4, 1, 2, 5]; // SPO POS OSP SOP PSO OPS

fn invalid() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, "bad control index")
}

fn sorted_key(row: Triple, order: Order) -> Triple {
    order.map(|i| row[i])
}
fn triple(key: Triple, order: Order) -> Triple {
    let mut row = [0; 3];
    for i in 0..3 {
        row[order[i]] = key[i];
    }
    row
}

fn push(mut key: u64, out: &mut Vec<u8>) {
    while key >= 128 {
        out.push(128 | (key as u8));
        key >>= 7;
    }
    out.push(key as u8);
}

fn pull(input: &mut &[u8]) -> io::Result<u64> {
    let mut result = 0;
    for shift in (0..64).step_by(7) {
        let (&b, rest) = input.split_first().ok_or_else(invalid)?;
        *input = rest;
        if shift == 63 && b > 1 {
            return Err(invalid());
        }
        result |= u64::from(b & 127) << shift;
        if b < 128 {
            if b == 0 && shift > 0 {
                return Err(invalid());
            }
            return Ok(result);
        }
    }
    Err(invalid())
}

fn read_u64(image: &mut &[u8]) -> io::Result<u64> {
    let mut bytes = [0; 8];
    image.read_exact(&mut bytes)?;
    Ok(u64::from_le_bytes(bytes))
}

fn extend(data: &mut &[u8], key: &mut Triple) -> io::Result<()> {
    let (&first, rest) = data.split_first().ok_or_else(invalid)?;
    *data = rest;
    let i = usize::from(first);
    let base = key.get_mut(i).ok_or_else(invalid)?;
    let delta = pull(data)?;
    if delta == 0 {
        return Err(invalid());
    }
    *base = base.checked_add(delta).ok_or_else(invalid)?;
    for v in &mut key[i + 1..] {
        *v = pull(data)?;
    }
    Ok(())
}

struct Run {
    first: Vec<(Triple, u64)>,
    data: Vec<u8>,
}

impl Run {
    fn encode(keys: &[Triple]) -> Self {
        let mut first = Vec::with_capacity(keys.len().div_ceil(PAGE));
        let mut data = Vec::new();
        for block in keys.chunks(PAGE) {
            first.push((block[0], data.len() as u64));
            for pair in block.windows(2) {
                let [prev, next] = [&pair[0], &pair[1]];
                let i = (0..3).find(|&j| prev[j] != next[j]).unwrap();
                data.push(i as u8);
                push(next[i] - prev[i], &mut data);
                for &value in &next[i + 1..] {
                    push(value, &mut data);
                }
            }
        }
        Run { first, data }
    }

    fn save(&self, out: &mut dyn Write) -> io::Result<()> {
        out.write_all(&(self.data.len() as u64).to_le_bytes())?;
        for &(key, base) in &self.first {
            for value in key.into_iter().chain([base]) {
                out.write_all(&value.to_le_bytes())?;
            }
        }
        out.write_all(&self.data)
    }

    fn restore(image: &mut &[u8], n: usize) -> io::Result<Self> {
        let bytes = usize::try_from(read_u64(image)?).map_err(|_| invalid())?;
        let blocks = n.div_ceil(PAGE);
        if blocks > image.len().saturating_sub(bytes) / 32 || bytes > image.len() {
            return Err(invalid());
        }
        let mut first = Vec::with_capacity(blocks);
        for _ in 0..blocks {
            let key = [read_u64(image)?, read_u64(image)?, read_u64(image)?];
            first.push((key, read_u64(image)?));
        }
        let (data, tail) = image.split_at(bytes);
        *image = tail;
        let mut cursor = data;
        let mut prev = None;
        for (i, &(mut key, offset)) in first.iter().enumerate() {
            if data.len() - cursor.len() != offset as usize || prev.is_some_and(|p| p >= key) {
                return Err(invalid());
            }
            for _ in 1..PAGE.min(n - i * PAGE) {
                extend(&mut cursor, &mut key)?;
            }
            prev = Some(key);
        }
        if !cursor.is_empty() {
            return Err(invalid());
        }
        Ok(Run {
            first,
            data: data.to_vec(),
        })
    }

    fn range(
        &self,
        n: usize,
        prefix: &[u64],
        lo: u64,
        hi: Option<u64>,
        work: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        let mut start = [0; 3];
        let fixed = prefix.len();
        start[..fixed].copy_from_slice(prefix);
        if fixed < 3 {
            if hi.is_some_and(|end| end <= lo) {
                return;
            }
            start[fixed] = lo;
        }
        let page = self
            .first
            .partition_point(|(key, _)| {
                work.read_bytes += 24;
                *key <= start
            })
            .saturating_sub(1);
        for (i, &(mut key, base)) in self.first.iter().enumerate().skip(page) {
            work.read_bytes += 32;
            let mut src = &self.data[base as usize..];
            for j in 0..PAGE.min(n - i * PAGE) {
                if j > 0 {
                    let before = src.len();
                    extend(&mut src, &mut key).expect("validated at open");
                    work.read_bytes += (before - src.len()) as u64;
                }
                work.decoded += 1;
                if key < start {
                    continue;
                }
                if &key[..fixed] != prefix
                    || (fixed < 3 && hi.is_some_and(|end| key[fixed] >= end))
                    || !emit(key)
                {
                    return;
                }
            }
        }
    }
}

pub struct Copies<const N: usize> {
    n: usize,
    runs: Vec<Run>,
}

impl<const N: usize> Index for Copies<N> {
    const NAME: &'static str = match N {
        1 => "one",
        3 => "cyclic",
        6 => "six",
        _ => panic!("invalid order count"),
    };
    const METERED: bool = true;

    fn build(sorted: &[Triple]) -> Self {
        assert!(sorted.is_sorted());
        let mut keys = sorted.to_vec();
        keys.dedup();
        let n = keys.len();
        let mut runs = vec![Run::encode(&keys)];
        for &i in &KIND[1..N] {
            keys.clear();
            keys.extend(sorted.iter().map(|row| sorted_key(*row, ORDERS[i])));
            keys.sort_unstable();
            keys.dedup();
            runs.push(Run::encode(&keys));
        }
        Copies { n, runs }
    }

    fn size(&self) -> Size {
        let mut sizes = Size {
            framing: (16 + N * 8) as u64,
            ..Size::default()
        };
        for (i, run) in self.runs.iter().enumerate() {
            let payload = (run.first.len() * 24 + run.data.len()) as u64;
            if i == 0 {
                sizes.payload = payload;
            } else {
                sizes.replicas += payload;
            }
            sizes.navigation += (run.first.len() * 8) as u64;
        }
        sizes
    }

    fn write(&self, out: &mut dyn Write) -> io::Result<()> {
        out.write_all(MAGIC)?;
        out.write_all(&[N as u8])?;
        out.write_all(&(self.n as u64).to_le_bytes())?;
        for run in &self.runs {
            run.save(out)?;
        }
        Ok(())
    }

    fn open(mut image: &[u8]) -> io::Result<Self> {
        if !image.starts_with(MAGIC) || image.get(7) != Some(&(N as u8)) {
            return Err(invalid());
        }
        image = &image[8..];
        let n = usize::try_from(read_u64(&mut image)?).map_err(|_| invalid())?;
        let runs = (0..N)
            .map(|_| Run::restore(&mut image, n))
            .collect::<Result<_, _>>()?;
        if !image.is_empty() {
            return Err(invalid());
        }
        Ok(Copies { n, runs })
    }

    fn visit(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        hi: Option<u64>,
        work: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        let available = &KIND[..N];
        if let Some(i) = available.iter().position(|&id| ORDERS[id] == order) {
            self.runs[i].range(self.n, prefix, lo, hi, work, &mut |key| {
                emit(triple(key, order))
            });
            return;
        }
        // Pick the longest contiguous grounded prefix. If its next coordinate
        // is the range variable the same half-open bound can prune this scan.
        let mut fixed = [None; 3];
        for (&pos, &value) in order.iter().zip(prefix) {
            fixed[pos] = Some(value);
        }
        let next = order.get(prefix.len());
        let (i, candidate, k) = available
            .iter()
            .enumerate()
            .map(|(i, &id)| {
                let a = ORDERS[id];
                let k = a.iter().take_while(|&&j| fixed[j].is_some()).count();
                (i, a, k)
            })
            .max_by_key(|&(_, a, k)| (k, a.get(k) == next))
            .unwrap();
        let mut base = [0; 3];
        for j in 0..k {
            base[j] = fixed[candidate[j]].unwrap();
        }
        let bounds = if candidate.get(k) == next {
            (lo, hi)
        } else {
            (0, None)
        };
        let mut rows = Vec::new();
        self.runs[i].range(self.n, &base[..k], bounds.0, bounds.1, work, &mut |key| {
            let row = triple(key, candidate);
            if order.iter().zip(prefix).all(|(&coord, &v)| row[coord] == v)
                && next
                    .is_none_or(|&coord| row[coord] >= lo && hi.is_none_or(|end| row[coord] < end))
            {
                rows.push(sorted_key(row, order));
            }
            true
        });
        work.buffered += rows.len() as u64;
        if rows.len() > 1 {
            work.sorted += rows.len() as u64;
            rows.sort_unstable();
        }
        for key in rows {
            if !emit(triple(key, order)) {
                break;
            }
        }
    }
}
