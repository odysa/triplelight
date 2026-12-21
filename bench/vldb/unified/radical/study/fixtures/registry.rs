//! Independent reverse-BFS oracle for the ordered 17-by-17 positive
//! demand. Read a headerless nondecreasing SPO u64le file, deduplicate
//! before sampling and emit one JSON object on stdout.
use std::{
    collections::VecDeque,
    fs::File,
    io::{self, BufReader, Read},
};

type Pair = [u64; 2];
type Matrix = [[usize; 17]; 17];

fn input(path: &str, mut want: Option<u64>) -> io::Result<(usize, u64, Vec<Pair>)> {
    let f = File::open(path)?;
    let bytes = f.metadata()?.len();
    if bytes % 24 != 0 {
        return Err(io::Error::other("truncated SPO file"));
    }
    let mut stream = BufReader::with_capacity(1 << 17, f);
    let mut last = None;
    let mut rows = 0;
    let mut edges = vec![];
    for _ in 0..bytes / 24 {
        let mut bytes = [0; 24];
        stream.read_exact(&mut bytes)?;
        let row = [0, 8, 16].map(|i| u64::from_le_bytes(bytes[i..i + 8].try_into().unwrap()));
        if last.is_some_and(|x| x > row) {
            return Err(io::Error::other("unordered SPO"));
        }
        if last == Some(row) {
            continue;
        }
        last = Some(row);
        rows += 1;
        let [s, p, o] = row;
        if p == *want.get_or_insert(p) {
            edges.push([s, o]);
        }
    }
    if edges.is_empty() {
        return Err(io::Error::other("empty predicate"));
    }
    Ok((rows, want.unwrap(), edges))
}

fn sample(edges: &[Pair]) -> ([Pair; 17], [Pair; 17]) {
    let mut left = [[0; 2]; 17];
    let mut right = [[0; 2]; 17];
    for k in 0..16 {
        let [s, o] = edges[k * edges.len() / 16];
        left[k] = [s, 1 + k as u64 % 3];
        right[k] = [o, 1 + k as u64 % 5];
    }
    left[16] = left[0];
    right[16] = right[0];
    left.sort_unstable();
    right.sort_unstable();
    (left, right)
}

fn reverse(mut edges: Vec<Pair>, left: &[Pair; 17], right: &[Pair; 17]) -> Matrix {
    edges.sort_unstable_by_key(|&[s, o]| [o, s]);
    let offset = |x| edges.partition_point(|e| e[1] < x);
    let mut out = [[0; 17]; 17];
    let mut epoch = vec![0u8; edges.len()];
    let mut work = VecDeque::new();
    for (j, &[t, _]) in right.iter().enumerate() {
        let first = offset(t);
        let id = (j + 1) as u8;
        epoch[first] = id;
        work.push_back((first, 1));
        while let Some((start, distance)) = work.pop_front() {
            for &[s, o] in &edges[start..] {
                if o != edges[start][1] {
                    break;
                }
                // Any actual edge can finish a positive path, even
                // when s is the original root of this reverse search.
                let mut i = left.partition_point(|row| row[0] < s);
                while i < 17 && left[i][0] == s {
                    if out[i][j] == 0 {
                        out[i][j] = distance;
                    }
                    i += 1;
                }
                let k = offset(s);
                if k < edges.len() && edges[k][1] == s && epoch[k] != id {
                    epoch[k] = id;
                    work.push_back((k, distance + 1));
                }
            }
        }
    }
    out
}

fn main() -> io::Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    if !(1..=2).contains(&args.len()) {
        return Err(io::Error::other("SPO.bin [P]"));
    }
    let want = args
        .get(1)
        .map(|p| p.parse())
        .transpose()
        .map_err(io::Error::other)?;
    let (rows, p, edges) = input(&args[0], want)?;
    let n = edges.len();
    let (left, right) = sample(&edges);
    let distance = reverse(edges, &left, &right);
    let mut pairs = 0;
    let mut weight = 0;
    for (i, a) in left.iter().enumerate() {
        for (j, b) in right.iter().enumerate() {
            if distance[i][j] > 0 {
                pairs += 1;
                weight += a[1] * b[1];
            }
        }
    }
    println!(
        r#"{{"schema":"ordered-positive-17-v1","rows":{rows},"predicate":{p},"predicate_edges":{n},"outer":"left","left":{left:?},"right":{right:?},"distance":{distance:?},"pairs":{pairs},"positive":{weight}}}"#
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn positive_diagonal_and_preserved_repeats() {
        let e = vec![[0, 0], [1, 2], [2, 1], [2, u64::MAX]];
        let (left, right) = sample(&e);
        assert_eq!(left.iter().filter(|x| x[0] == 0).count(), 5);
        let d = reverse(e, &left, &right);
        for i in 0..17 {
            for j in 0..17 {
                let a = left[i][0] as usize;
                let b = match right[j][0] {
                    u64::MAX => 3,
                    x => x as usize,
                };
                assert_eq!(d[i][j], [[1, 0, 0, 0], [0, 2, 1, 2], [0, 1, 2, 1]][a][b]);
            }
        }
    }
}
