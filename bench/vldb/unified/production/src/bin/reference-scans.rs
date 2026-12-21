//! Offline truth for full and one-bound scans. Does not call a relation
//! implementation or its traversal, query, ordering or result-consumer code.
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    env,
    fs::{self, File},
    io::{self, BufReader, Read},
};

type Row = [u64; 3];
const ORDERS: [[usize; 3]; 6] = [
    [0, 1, 2],
    [0, 2, 1],
    [1, 0, 2],
    [1, 2, 0],
    [2, 0, 1],
    [2, 1, 0],
];

fn source<R: Read>(mut input: R, n: usize) -> io::Result<Vec<Row>> {
    let mut rows = Vec::with_capacity(n);
    for _ in 0..n {
        let mut row = [0; 3];
        for v in &mut row {
            let mut bytes = [0; 8];
            input.read_exact(&mut bytes)?;
            *v = u64::from_le_bytes(bytes);
        }
        if rows.last().is_some_and(|prior| *prior >= row) {
            return Err(io::Error::other("need distinct ascending SPO rows"));
        }
        rows.push(row);
    }
    if input.read(&mut [0])? != 0 || n == 0 {
        return Err(io::Error::other("invalid row stream length"));
    }
    Ok(rows)
}

fn digest(rows: &[Row]) -> Value {
    let mut sha = Sha256::new();
    let mut fold = 0u64;
    let mut block = [[0u8; 8]; 3 * 256];
    for chunk in rows.chunks(256) {
        for (to, &v) in block.iter_mut().zip(chunk.iter().flatten()) {
            to.copy_from_slice(&v.to_le_bytes());
            fold = fold.rotate_left(7).wrapping_add(v);
        }
        sha.update(block[..3 * chunk.len()].as_flattened());
    }
    let code = production::digest_hex(sha);
    json!({"rows":rows.len(),"fold":fold,"sha256":code,"scalar":null})
}

fn project(mut rows: Vec<Row>, at: &[usize]) -> io::Result<Value> {
    if at.is_empty() || at.iter().any(|&i| i >= rows.len()) {
        return Err(io::Error::other("invalid sample ranks"));
    }
    let sample = at.iter().map(|&i| rows[i]).collect::<Vec<_>>();
    let mut complete = Vec::new();
    let mut bound = Vec::new();
    for (order, [a, b, c]) in ORDERS.into_iter().enumerate() {
        if order > 0 {
            rows.sort_unstable_by_key(|r| [r[a], r[b], r[c]]);
        }
        complete.push(digest(&rows));
        // The one-binding scan uses the last permutation with this lead.
        if order % 2 == 1 {
            let mut answers = Vec::new();
            for q in &sample {
                let lo = rows.partition_point(|r| r[a] < q[a]);
                let hi = rows.partition_point(|r| r[a] <= q[a]);
                answers.push(digest(&rows[lo..hi]));
            }
            bound.push(answers);
        }
    }
    Ok(
        json!({"schema":"complete-scans-v1","sample":sample,"ranks":at,
              "rows":rows.len(),"complete":complete,"bound":bound}),
    )
}

fn main() -> io::Result<()> {
    let args = env::args_os().collect::<Vec<_>>();
    if args.len() != 3 {
        return Err(io::Error::other("reference-scans SPO RANKS.json"));
    }
    let at: Vec<usize> = serde_json::from_slice(&fs::read(&args[2])?)?;
    let input = File::open(&args[1])?;
    let count = usize::try_from(input.metadata()?.len() / 24).map_err(io::Error::other)?;
    let rows = source(BufReader::with_capacity(1 << 20, input), count)?;
    println!("{}", project(rows, &at)?);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reject_repetition_truncation_and_excess() {
        assert!(source(&[0; 48][..], 2).is_err());
        for size in [1, 23, 25, 48] {
            assert!(source(&vec![0; size][..], 1).is_err());
        }
        assert!(project(vec![[1, 1, 1]], &[1]).is_err());
    }

    #[test]
    fn scans_are_in_key_order_with_original_rows() {
        let t = [[1, 5, 9], [2, 4, 9], [2, 5, 3], [2, 5, u64::MAX]];
        let p = project(t.to_vec(), &[0, 2]).unwrap();
        assert_eq!(p["complete"][0], digest(&t));
        assert_eq!(p["complete"][5], digest(&[t[2], t[1], t[0], t[3]]));
        assert_eq!(p["bound"][0][1], digest(&[t[2], t[1], t[3]]));
        assert_eq!(p["bound"][1][0], digest(&[t[2], t[0], t[3]]));
        assert_eq!(p["bound"][2][0], digest(&[t[1], t[0]]));
    }
}
