//! Exact physical-order comparison against independent raw SPO data.
//! No image parsing, engine code, external crates, or temporary sort files.
use std::{
    env,
    ffi::{OsStr, OsString},
    fs::File,
    io::{self, Read},
    process::ExitCode,
};

type Row = [u64; 3];
const BYTES: usize = 24;
const BLOCK: usize = 16_384;

fn order_map(order: &str) -> io::Result<[usize; 3]> {
    match order {
        "SPO" => Ok([0, 1, 2]),
        "SOP" => Ok([0, 2, 1]),
        "PSO" => Ok([1, 0, 2]),
        "POS" => Ok([1, 2, 0]),
        "OSP" => Ok([2, 0, 1]),
        "OPS" => Ok([2, 1, 0]),
        _ => Err(io::Error::other("invalid physical order")),
    }
}

fn decode(bytes: &[u8]) -> Row {
    std::array::from_fn(|i| u64::from_le_bytes(bytes[8 * i..8 * i + 8].try_into().unwrap()))
}

fn endpoint(row: Option<Row>) -> String {
    row.map_or_else(|| "-".into(), |[a, b, c]| format!("{a},{b},{c}"))
}

fn fill(reader: &mut dyn Read, buf: &mut [u8]) -> io::Result<usize> {
    let mut done = 0;
    while done < buf.len() {
        match reader.read(&mut buf[done..]) {
            Ok(0) => break,
            Ok(k) => done += k,
            Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
            Err(e) => return Err(e),
        }
    }
    Ok(done)
}

fn compare(reader: &mut dyn Read, offset: usize, rows: &[Row], buf: &mut [u8]) -> io::Result<()> {
    let bytes = rows.len() * BYTES;
    let actual = fill(reader, &mut buf[..bytes])?;
    for (i, (want, wire)) in rows
        .iter()
        .zip(buf[..actual].chunks_exact(BYTES))
        .enumerate()
    {
        let got = decode(wire);
        if got != *want {
            return Err(io::Error::other(format!(
                "mismatch row={} expected={want:?} observed={got:?}",
                offset + i
            )));
        }
    }
    if actual != bytes {
        return Err(io::Error::other(format!(
            "short scan bytes={} partial={} expected_next={:?}",
            offset * BYTES + actual,
            actual % BYTES,
            rows[actual / BYTES]
        )));
    }
    Ok(())
}

// An invalid scan never suppresses verification of its siblings.
struct Candidate {
    path: OsString,
    stream: io::Result<Box<dyn Read>>,
}

impl Candidate {
    fn open(path: OsString) -> Self {
        let stream: io::Result<Box<dyn Read>> = if path == "-" {
            Ok(Box::new(io::stdin().lock()))
        } else {
            File::open(&path).map(|file| Box::new(file) as Box<dyn Read>)
        };
        Self { path, stream }
    }

    fn check(&mut self, offset: usize, rows: &[Row], buf: &mut [u8]) {
        if let Ok(input) = &mut self.stream
            && let Err(e) = compare(input, offset, rows, buf)
        {
            self.stream = Err(e);
        }
    }

    fn finish(self, index: usize, total: usize) -> bool {
        let eof = self.stream.and_then(|mut input| {
            if fill(&mut input, &mut [0])? != 0 {
                return Err(io::Error::other(format!(
                    "extra data at byte {}",
                    total * BYTES
                )));
            }
            Ok(())
        });
        match eof {
            Ok(()) => {
                println!("ok\tindex={index}\tfile={:?}\trows={total}", self.path);
                true
            }
            Err(e) => {
                println!("failed\tindex={index}\tfile={:?}\terror={e}", self.path);
                false
            }
        }
    }
}

struct Check {
    scans: Vec<Candidate>,
    buffer: Vec<u8>,
    rows: usize,
    first: Option<Row>,
    last: Option<Row>,
}

impl Check {
    fn feed(&mut self, reference: &[Row]) -> io::Result<()> {
        if reference.is_empty() {
            return Ok(());
        }
        if self.last.is_some_and(|prev| prev >= reference[0])
            || reference.windows(2).any(|p| p[0] >= p[1])
        {
            return Err(io::Error::other("reference order is not strict"));
        }
        self.first.get_or_insert(reference[0]);
        self.last = reference.last().copied();
        for scan in &mut self.scans {
            scan.check(self.rows, reference, &mut self.buffer);
        }
        self.rows += reference.len();
        Ok(())
    }

    fn finish(self, order: &str) -> bool {
        println!(
            "reference\torder={order}\trows={}\tbytes={}\tfirst={}\tlast={}",
            self.rows,
            self.rows * BYTES,
            endpoint(self.first),
            endpoint(self.last)
        );
        let mut ok = true;
        for (i, scan) in self.scans.into_iter().enumerate() {
            ok &= scan.finish(i, self.rows);
        }
        ok
    }
}

fn reference(path: &OsStr, order: &str, mapping: RowOrder, check: &mut Check) -> io::Result<()> {
    let mut source = File::open(path)?;
    let meta = source.metadata()?;
    if !meta.is_file() || meta.len() % BYTES as u64 != 0 {
        return Err(io::Error::other(
            "source must be a regular file of whole 24-byte records",
        ));
    }
    let size = usize::try_from(meta.len()).map_err(io::Error::other)?;
    let count = size / BYTES;
    let mut buffer = vec![0; BLOCK * BYTES];
    let mut rows = Vec::new();
    rows.try_reserve_exact(if order == "SPO" { BLOCK } else { count })
        .map_err(io::Error::other)?;
    let mut prev = None;
    for base in (0..count).step_by(BLOCK) {
        let len = BLOCK.min(count - base) * BYTES;
        source.read_exact(&mut buffer[..len])?;
        for (i, bytes) in buffer[..len].chunks_exact(BYTES).enumerate() {
            let spo = decode(bytes);
            if prev.is_some_and(|prior| prior >= spo) {
                return Err(io::Error::other(format!(
                    "source must be strictly increasing SPO at row {} prev={prev:?} row={spo:?}",
                    base + i
                )));
            }
            prev = Some(spo);
            rows.push(mapping.map(|index| spo[index]));
        }
        if order == "SPO" {
            check.feed(&rows)?;
            rows.clear();
        }
    }
    if fill(&mut source, &mut [0])? != 0 {
        return Err(io::Error::other("source grew during verification"));
    }
    if order != "SPO" {
        rows.sort_unstable();
        for block in rows.chunks(BLOCK) {
            check.feed(block)?;
        }
    }
    if check.rows != count {
        return Err(io::Error::other("reference row count changed"));
    }
    Ok(())
}

type RowOrder = [usize; 3];

fn run() -> io::Result<bool> {
    let args: Vec<_> = env::args_os().skip(1).collect();
    let [source, order, first, rest @ ..] = &args[..] else {
        return Err(io::Error::other(
            "usage: compare SOURCE.spo ORDER SCAN [SCAN ...]",
        ));
    };
    let order = order
        .to_str()
        .ok_or_else(|| io::Error::other("invalid order"))?;
    let mapping = order_map(order)?;
    let paths = std::iter::once(first).chain(rest);
    if paths.clone().filter(|p| p.as_os_str() == "-").count() > 1 {
        return Err(io::Error::other("stdin can be selected only once"));
    }
    let mut check = Check {
        scans: paths.cloned().map(Candidate::open).collect(),
        buffer: vec![0; BLOCK * BYTES],
        rows: 0,
        first: None,
        last: None,
    };
    reference(source, order, mapping, &mut check)?;
    Ok(check.finish(order))
}

fn main() -> ExitCode {
    match run() {
        Ok(true) => ExitCode::SUCCESS,
        Ok(false) => ExitCode::FAILURE,
        Err(e) => {
            eprintln!("error\t{e}");
            ExitCode::from(2)
        }
    }
}
