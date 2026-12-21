//! Charge the full in-memory reference sort for a projected ordered feed.
//! Input is a strict SPO set of little-endian u64 triples. Output contains
//! physical keys and may go to a fresh file or directly to a verifier.
use std::fs::File;
use std::io::{self, BufReader, BufWriter, Read, Write};
use std::time::Instant;

fn invalid(message: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidInput, message)
}

fn permutation(name: &str) -> io::Result<[usize; 3]> {
    match name {
        "spo" => Ok([0, 1, 2]),
        "sop" => Ok([0, 2, 1]),
        "pso" => Ok([1, 0, 2]),
        "pos" => Ok([1, 2, 0]),
        "osp" => Ok([2, 0, 1]),
        "ops" => Ok([2, 1, 0]),
        _ => Err(invalid("unknown permutation")),
    }
}

fn project(mut input: impl Read, n: usize, order: [usize; 3]) -> io::Result<Vec<[u64; 3]>> {
    let mut previous = None;
    let mut sorted = Vec::new();
    sorted.try_reserve_exact(n).map_err(io::Error::other)?;
    for _ in 0..n {
        let mut row = [0; 3];
        for id in &mut row {
            let mut wire = [0; 8];
            input.read_exact(&mut wire)?;
            *id = u64::from_le_bytes(wire);
        }
        if previous.is_some_and(|p| p >= row) {
            return Err(invalid("source must be a strict SPO set"));
        }
        sorted.push(order.map(|i| row[i]));
        previous = Some(row);
    }
    if input.read(&mut [0])? != 0 {
        return Err(invalid("expected end of SPO feed"));
    }
    sorted.sort_unstable();
    Ok(sorted)
}

fn emit(rows: &[[u64; 3]], out: impl Write) -> io::Result<()> {
    let mut output = BufWriter::with_capacity(1 << 20, out);
    for row in rows {
        for id in row {
            output.write_all(&id.to_le_bytes())?;
        }
    }
    output.flush()
}

fn main() -> io::Result<()> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let [name, source, n, destination] = args.as_slice() else {
        return Err(invalid("ORDER SOURCE DISTINCT OUTPUT (or - for stdout)"));
    };
    let order = permutation(name)?;
    let n: usize = n.parse().map_err(|_| invalid("bad count"))?;
    let start = Instant::now();
    let input = File::open(source)?;
    let bytes = n.checked_mul(24).ok_or_else(|| invalid("bad length"))?;
    if input.metadata()?.len() != bytes as u64 {
        return Err(invalid("wrong input length"));
    }
    let rows = project(BufReader::with_capacity(1 << 20, input), n, order)?;
    let load_sort_ns = start.elapsed().as_nanos();
    let copy = Instant::now();
    if destination == "-" {
        emit(&rows, io::stdout().lock())?;
    } else {
        let file = File::create_new(destination)?;
        emit(&rows, &file)?;
        file.sync_data()?;
    }
    eprintln!(
        "{{\"order\":\"{name}\",\"rows\":{n},\"bytes\":{bytes},\"capacity\":{},\"load_sort_ns\":{load_sort_ns},\"emit_ns\":{}}}",
        rows.capacity(),
        copy.elapsed().as_nanos(),
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rotate_then_order_exactly() {
        let mut source = vec![];
        emit(
            &[[0, 5, 8], [7, 0, u64::MAX], [7, 4, 1], [7, 5, 2]],
            &mut source,
        )
        .unwrap();
        let rotated = project(&source[..], 4, permutation("pos").unwrap()).unwrap();
        assert_eq!(rotated, [[0, u64::MAX, 7], [4, 1, 7], [5, 2, 7], [5, 8, 0]]);
        for name in ["spo", "sop", "pso", "pos", "osp", "ops"] {
            let order = permutation(name).unwrap();
            let mut restored: Vec<_> = project(&source[..], 4, order)
                .unwrap()
                .into_iter()
                .map(|key| {
                    let mut original = [0; 3];
                    for (i, j) in order.into_iter().enumerate() {
                        original[j] = key[i];
                    }
                    original
                })
                .collect();
            restored.sort_unstable();
            let mut output = vec![];
            emit(&restored, &mut output).unwrap();
            assert_eq!(source, output);
        }
        assert!(permutation("sss").is_err());
    }

    #[test]
    fn reject_duplicate_inverted_incomplete_and_trailing_sources() {
        for last in [1, 2] {
            let mut source = vec![];
            emit(&[[2, 1, 0], [last, 1, 0]], &mut source).unwrap();
            assert!(project(&source[..], 2, [0, 1, 2]).is_err());
        }
        for n in 0..=25 {
            assert_eq!(project(&[0; 25][..n], 1, [2, 0, 1]).is_ok(), n == 24);
        }
        assert!(project(&[][..], 0, [0, 2, 1]).unwrap().is_empty());
    }
}
