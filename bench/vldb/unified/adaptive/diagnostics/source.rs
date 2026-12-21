//! Dedicated file-source probe. The construction timer includes input
//! reads. Exact verification consumes a second pass after serialization.
use crate::{
    adaptive::{Policy, Relation, Strategy},
    contract::{Index, Triple, Work, ORDERS},
    paged::{self, Archive, Query, Traffic},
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
    let streamed = cap.starts_with("pages");
    let limit = if full {
        0
    } else {
        cap.trim_start_matches("pages")
            .parse::<usize>()
            .expect("input row cap")
    };
    let clock = Instant::now();
    let file = File::open(data)?;
    let bytes = file.metadata()?.len();
    let mut count = 0u64;
    let source = rows(BufReader::with_capacity(BUFFER, file)).inspect(|_| count += 1);
    let (index, size, build, write) = if streamed {
        let mut sink = BufWriter::with_capacity(BUFFER, File::create_new(output)?);
        let size = paged::write(source, &mut sink, limit, policy, |_, _, _| 1)?;
        sink.flush()?;
        (None, size, clock.elapsed().as_nanos(), 0)
    } else {
        let index = if full {
            let all = source.collect::<io::Result<Vec<_>>>()?;
            Relation::with_policy(&all, policy, |_, _, _| 1)
        } else {
            Relation::streamed(source, &mut scratch, limit, policy, |_, _, _| 1)?
        };
        let build = clock.elapsed().as_nanos();
        let size = index.size();
        let start = Instant::now();
        let mut file = BufWriter::with_capacity(BUFFER, File::create_new(output)?);
        index.write(&mut file)?;
        file.flush()?;
        (Some(index), size, build, start.elapsed().as_nanos())
    };
    let combined = clock.elapsed().as_nanos();
    let disk = scratch.metadata()?.len();
    let mut image = File::open(output)?;
    let length = image.metadata()?.len();
    assert_eq!(count * 24, bytes);
    assert_eq!(
        length,
        size.framing + size.payload + size.navigation + size.replicas
    );
    let mut reference = rows(BufReader::with_capacity(BUFFER, File::open(data)?));
    let start = Instant::now();
    let mut checked = 0u64;
    let mut charge = Traffic::default();
    let mut compare = |row| {
        assert_eq!(row, reference.next().unwrap().unwrap());
        checked += 1;
        true
    };
    let mut head = [0u8; 20];
    let magic = if let Some(index) = &index {
        image.read_exact(&mut head)?;
        charge.parts = u64::from(u32::from_le_bytes(head[8..12].try_into().unwrap()));
        assert_eq!(count, u64::from_le_bytes(head[12..20].try_into().unwrap()));
        index.visit(ORDERS[0], &[], 0, None, &mut charge.local, &mut compare);
        std::str::from_utf8(&head[..8]).unwrap()
    } else {
        let mut file = Archive::open(image, &mut charge)?;
        file.visit(
            Query::new(ORDERS[0], &[], 0, None)?,
            &mut charge,
            &mut compare,
        )?;
        assert_eq!(charge.directory + charge.images, length);
        "TLPAGE01"
    };
    assert!(reference.next().is_none());
    assert_eq!(checked, count);
    let verify = start.elapsed().as_nanos();
    let Traffic {
        directory,
        images,
        leaves,
        parts,
        local,
        ..
    } = charge;
    let Work {
        read_bytes,
        decoded,
        buffered,
        sorted,
    } = local;
    let crate::contract::Size {
        framing,
        payload,
        navigation,
        replicas,
    } = size;
    println!(
        r#"{{"rows":{count},"checked":{checked},"input_bytes":{bytes},"buffer":{BUFFER},"limit":{limit},"scratch_bytes":{disk},"image_bytes":{length},"magic":"{magic}","parts":{parts},"build_ns":{build},"write_ns":{write},"build_write_ns":{combined},"verify_ns":{verify},"directory_bytes":{directory},"window_bytes":{images},"windows":{leaves},"framing":{framing},"payload":{payload},"navigation":{navigation},"replicas":{replicas},"read_bytes":{read_bytes},"decoded":{decoded},"buffered":{buffered},"sorted":{sorted}}}"#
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
