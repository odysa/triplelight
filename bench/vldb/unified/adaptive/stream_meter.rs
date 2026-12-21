//! Dedicated file-source probe. The construction timer includes input
//! reads. Exact verification consumes a second pass after serialization.
use crate::{
    adaptive::{Policy, Relation, Strategy},
    contract::{Index, Triple, Work, ORDERS},
};
use std::{
    fs::File,
    io::{self, BufRead, BufReader, BufWriter, Read, Write},
    time::Instant,
};

const BUFFER: usize = 64 * 1024;

fn rows(mut file: impl BufRead) -> impl Iterator<Item = io::Result<Triple>> {
    let mut ended = false;
    std::iter::from_fn(move || {
        if ended {
            return None;
        }
        let mut raw = [0u8; 24];
        match file.fill_buf() {
            Ok([]) => return None,
            Err(e) => {
                ended = true;
                return Some(Err(e));
            }
            Ok(_) => {}
        }
        if let Err(e) = file.read_exact(&mut raw) {
            ended = true;
            return Some(Err(e));
        }
        Some(Ok(std::array::from_fn(|i| {
            u64::from_le_bytes(raw[8 * i..8 * i + 8].try_into().unwrap())
        })))
    })
}

pub(super) fn probe(data: &str, cap: &str, scratch: &str, output: &str) -> io::Result<()> {
    let mut scratch = File::create_new(scratch)?;
    let policy = Policy {
        strategy: Strategy::Anchors,
        ..Policy::default()
    };
    let full = cap == "loaded";
    let limit = if full {
        0
    } else {
        cap.parse::<usize>().expect("input row cap")
    };
    let clock = Instant::now();
    let file = File::open(data)?;
    let bytes = file.metadata()?.len();
    let mut count = 0u64;
    let source = rows(BufReader::with_capacity(BUFFER, file)).inspect(|_| count += 1);
    let index = if full {
        let all = source.collect::<io::Result<Vec<_>>>()?;
        Relation::with_policy(&all, policy, |_, _, _| 1)
    } else {
        Relation::streamed(source, &mut scratch, limit, policy, |_, _, _| 1)?
    };
    let build = clock.elapsed().as_nanos();
    let disk = scratch.metadata()?.len();
    let size = index.size();
    let start = Instant::now();
    let mut file = BufWriter::with_capacity(BUFFER, File::create_new(output)?);
    index.write(&mut file)?;
    file.flush()?;
    let write = start.elapsed().as_nanos();
    drop(file);
    let mut image = File::open(output)?;
    let length = image.metadata()?.len();
    let mut head = [0u8; 20];
    image.read_exact(&mut head)?;
    let magic = std::str::from_utf8(&head[..8]).unwrap();
    let parts = u32::from_le_bytes(head[8..12].try_into().unwrap());
    let expected = u64::from_le_bytes(head[12..20].try_into().unwrap());
    assert_eq!(count, expected);
    assert_eq!(count * 24, bytes);
    assert_eq!(
        length,
        size.framing + size.payload + size.navigation + size.replicas
    );
    let mut reference = rows(BufReader::with_capacity(BUFFER, File::open(data)?));
    let mut work = Work::default();
    let start = Instant::now();
    let mut checked = 0u64;
    index.visit(ORDERS[0], &[], 0, None, &mut work, &mut |row| {
        assert_eq!(row, reference.next().unwrap().unwrap());
        checked += 1;
        true
    });
    assert!(reference.next().is_none());
    assert_eq!(checked, count);
    let verify = start.elapsed().as_nanos();
    let Work {
        read_bytes,
        decoded,
        buffered,
        sorted,
    } = work;
    let crate::contract::Size {
        framing,
        payload,
        navigation,
        replicas,
    } = size;
    println!(
        r#"{{"rows":{count},"checked":{checked},"input_bytes":{bytes},"buffer":{BUFFER},"limit":{limit},"scratch_bytes":{disk},"image_bytes":{length},"magic":"{magic}","parts":{parts},"build_ns":{build},"write_ns":{write},"verify_ns":{verify},"framing":{framing},"payload":{payload},"navigation":{navigation},"replicas":{replicas},"read_bytes":{read_bytes},"decoded":{decoded},"buffered":{buffered},"sorted":{sorted}}}"#
    );
    Ok(())
}

#[test]
fn source_reader_reports_all_partial_rows() {
    let row = [0u8; 48];
    for n in 1..24 {
        let mut input = rows(&row[..24 + n]);
        assert_eq!(input.next().unwrap().unwrap(), [0, 0, 0]);
        assert_eq!(
            input.next().unwrap().unwrap_err().kind(),
            io::ErrorKind::UnexpectedEof
        );
        assert!(input.next().is_none());
    }
}
