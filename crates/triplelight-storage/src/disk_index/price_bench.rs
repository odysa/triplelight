//! Replay a deterministic sample of existing POS blocks against freshly
//! encoded OSP endpoints. Keep the original ranks for eligibility, even
//! if compacting the sample makes distant frames physically adjacent.
use super::{
    BLOCK_ROWS, DiskIndex, Format, IndexVersion, Policy, balance, shared, write_index_format,
};
use crate::{block_codec::slice, model::TermId};
use sha2::{Digest, Sha256};
use std::io::{BufWriter, Write};
use std::os::unix::fs::FileExt;
use std::{collections::BTreeSet, env, fs, fs::File, path::PathBuf};

type Key = [TermId; 3];

fn sample(pos: &DiskIndex<3>, osp: &DiskIndex<3>) -> Vec<(u64, Vec<Key>, u64, u64)> {
    let locate = |[p, o, s]: Key| {
        let range = osp.range(&[o, s, p]).unwrap();
        assert_eq!(range.end - range.start, 1);
        range.start
    };
    let blocks = pos.block_count() as u64;
    let n = blocks.min(1024);
    // Exactly the same disjoint windows as verify_frames.py with seed 44.
    (0..n)
        .map(|i| {
            let start = blocks * i / n;
            let width = blocks * (i + 1) / n - start;
            let draw = Sha256::digest(format!("44/{i}"));
            let id = start + u64::from_le_bytes(draw[..8].try_into().unwrap()) % width;
            let rows = pos.read_block(id).unwrap();
            let first = locate(rows[0]);
            let last = locate(*rows.last().unwrap());
            (id, rows, first, last)
        })
        .collect()
}

fn full_reference(
    donor: &DiskIndex<3>,
    rows: &[Key],
    first: u64,
    last: u64,
    wide: bool,
) -> Option<Vec<u8>> {
    if wide {
        return None;
    }
    let span = (last - first + 1) as usize;
    if rows[0][0] == rows.last().unwrap()[0] {
        assert!(span >= rows.len());
        if span > rows.len() {
            return Some(donor.filtered_reference(first, span).to_vec());
        }
    } else if span != rows.len()
        || rows
            .iter()
            .enumerate()
            .any(|(i, &[p, o, s])| donor.get(first + i as u64).unwrap() != [o, s, p])
    {
        return None;
    }
    Some(donor.reference(first, span).to_vec())
}

fn endpoint_hits(donor: &DiskIndex<3>, first: u64, last: u64, predicate: TermId) -> balance::Edges {
    let mut edges = balance::Edges::default();
    for id in [first / BLOCK_ROWS, last / BLOCK_ROWS] {
        let source = donor.read_block(id).unwrap();
        for (i, row) in source.iter().enumerate() {
            let rank = id * BLOCK_ROWS + i as u64;
            if (first..=last).contains(&rank) && row[2] == predicate {
                edges.observe(first, rank);
            }
        }
    }
    edges
}

// A whole or partial donor is read in one call. Slice callbacks record
// the actual requests, including any bytes read across a physical gap.
fn check(
    file: &File,
    codec: Format,
    data: &[u8],
    rows: &[Key],
    limit: u16,
    decoded: &mut Vec<Key>,
) -> (&'static str, usize, usize) {
    let nbytes = |at| u16::from_le_bytes(data[at..at + 2].try_into().unwrap()) as usize;
    let n = rows.len();
    let result = if data.len() < 27 {
        shared::project(file, data, n, codec, decoded).unwrap();
        ("whole", nbytes(10) + nbytes(16), 1)
    } else if slice::encoded(data) || slice::endpoint(data) {
        let (mut bytes, mut calls) = (0, 0);
        slice::project(
            codec,
            data,
            n,
            rows[n - 1],
            decoded,
            limit,
            |offset, buf| {
                calls += 1;
                bytes += buf.len();
                file.read_exact_at(buf, offset)
            },
        )
        .unwrap();
        ("slice", bytes, calls)
    } else if balance::has_donor(data) {
        balance::project(file, data, n, codec, decoded).unwrap();
        (
            if data[24] == 254 { "prefix" } else { "suffix" },
            nbytes(data.len() - 7),
            1,
        )
    } else {
        codec.decode_into(data, n, decoded).unwrap();
        ("inline", 0, 0)
    };
    assert_eq!(decoded, rows);
    result
}

// Private replay stream for the independent decoder. The original
// source ranks prevent compacted endpoint samples from inventing
// adjacency that did not exist on disk.
fn export_menu(
    output: &mut impl Write,
    file: &File,
    codec: Format,
    sample: (u64, u64, u64),
    rows: &[Key],
    choices: &[Vec<u8>],
) {
    for value in [sample.0, sample.1, sample.2, choices.len() as u64] {
        output.write_all(&value.to_le_bytes()).unwrap();
    }
    let mut decoded = Vec::new();
    for data in choices {
        let (_, bytes, calls) = check(file, codec, data, rows, 0, &mut decoded);
        let (_, merged, requests) = check(file, codec, data, rows, u16::MAX, &mut decoded);
        let crc = crate::block_codec::crc32c(data);
        for n in [data.len(), bytes, calls, merged, requests] {
            output
                .write_all(&u16::try_from(n).unwrap().to_le_bytes())
                .unwrap();
        }
        output.write_all(&crc.to_le_bytes()).unwrap();
        output.write_all(data).unwrap();
    }
}

#[test]
#[ignore]
fn projected_pos_prices() {
    let dir = PathBuf::from(env::var_os("TL_FRAME_DIR").expect("set TL_FRAME_DIR"));
    let export = env::var_os("TL_POS_REPLAY_DIR").map(PathBuf::from);
    let mut endpoints = env::var_os("TL_POS_ENDPOINT_REPLAY").map(|path| {
        let mut out = BufWriter::new(File::create_new(path).unwrap());
        writeln!(out, "codec,block,kind,wide,hits,stored,source,calls,crc").unwrap();
        out
    });
    let mut profiles = env::var_os("TL_POS_PROFILE_REPLAY").map(|path| {
        let mut out = BufWriter::new(File::create_new(path).unwrap());
        writeln!(out,"codec,block,rate,profile_crc32c,full_a,measure_a,measure_b,full_b,measure_c,full_c,full_d,measure_d").unwrap();
        out
    });
    if let Some(root) = &export {
        fs::create_dir(root).unwrap();
    }
    let pos = DiskIndex::<3>::open(dir.join("pos")).unwrap();
    let osp = DiskIndex::<3>::open(dir.join("osp")).unwrap();
    assert_eq!(pos.len(), osp.len());
    assert!(!pos.is_empty());
    let selected = sample(&pos, &osp);
    let ids: Vec<_> = selected
        .iter()
        .flat_map(|(_, _, a, b)| [a / BLOCK_ROWS, b / BLOCK_ROWS])
        .collect::<BTreeSet<_>>()
        .into_iter()
        .collect();
    let compact = |rank: u64| {
        let id = ids.binary_search(&(rank / BLOCK_ROWS)).unwrap();
        id as u64 * BLOCK_ROWS + rank % BLOCK_ROWS
    };
    let count = (ids.len() as u64 - 1) * BLOCK_ROWS
        + (osp.len() - ids.last().unwrap() * BLOCK_ROWS).min(BLOCK_ROWS);
    let path = env::temp_dir().join(format!("tl-osp-sample-{}", std::process::id()));
    eprintln!("codec,block,rows,span,policy,reads_per_k,kind,stored,source");
    for (name, version, codec) in [
        ("v5", IndexVersion::V5, Format::Rotated),
        ("all", IndexVersion::V6(Policy::All), Format::Adaptive),
    ] {
        let rows = ids
            .iter()
            .flat_map(|&id| osp.read_block(id).unwrap().into_iter().map(Ok));
        write_index_format(File::create_new(&path).unwrap(), count, rows, version).unwrap();
        let donor = DiskIndex::<3>::open(&path).unwrap();
        let file = File::open(&path).unwrap();
        let mut output = export.as_ref().map(|root| {
            let destination = root.join(name);
            fs::create_dir(&destination).unwrap();
            fs::copy(&path, destination.join("osp")).unwrap();
            let mut stream = BufWriter::new(File::create_new(destination.join("options")).unwrap());
            stream.write_all(b"TLCHOI01").unwrap();
            for n in [selected.len(), ids.len()] {
                stream.write_all(&(n as u64).to_le_bytes()).unwrap();
            }
            for id in &ids {
                stream.write_all(&id.to_le_bytes()).unwrap();
            }
            stream
        });
        fs::remove_file(&path).unwrap();
        for &(id, ref rows, a, b) in &selected {
            let n = rows.len();
            let wide = a > b || b / BLOCK_ROWS > a / BLOCK_ROWS + 1;
            let (first, last) = (compact(a), compact(b));
            let whole = full_reference(&donor, rows, first, last, wide);
            let edges = (rows[0][0] == rows[n - 1][0] && first / BLOCK_ROWS != last / BLOCK_ROWS)
                .then(|| endpoint_hits(&donor, first, last, rows[0][0]));
            let scope = match whole.as_ref().map(Vec::len) {
                Some(shared::REFERENCE) => "contiguous",
                Some(shared::FILTER_REFERENCE) => "interrupted",
                _ if edges.is_some() => "wide",
                _ => "mixed",
            };
            let local = version.encode(rows).unwrap().len();
            eprintln!("{name},{id},{n},{scope},local,0,inline,{local},0");
            let mut decoded = Vec::<Key>::new();
            let mut window = slice::Window::default();
            let can_slice = rows[0][0] == rows[n - 1][0] && whole.is_some();
            if can_slice {
                let blocks = (first / BLOCK_ROWS) as usize..(last / BLOCK_ROWS + 1) as usize;
                donor
                    .visit_encoded(blocks, |offset, frame, rows| {
                        window.advance(offset, frame, rows);
                        Ok(())
                    })
                    .unwrap();
            }
            let range =
                || window.interval((first % BLOCK_ROWS) as usize, (last - first + 1) as usize);
            let make = || {
                balance::Frame::new(
                    rows,
                    version,
                    whole.as_deref(),
                    edges.as_ref().and_then(|e| e.donors(&donor, first, last)),
                    can_slice.then(range),
                )
            };
            if let Some(out) = &mut endpoints
                && edges.is_some()
            {
                for (kind, rank) in [("first", first), ("last", last)] {
                    let prefix = kind == "first";
                    let block = (rank / BLOCK_ROWS) as usize;
                    let cut = (rank % BLOCK_ROWS) as usize;
                    donor
                        .visit_encoded(block..block + 1, |offset, frame, source| {
                            let mut donor = slice::Window::default();
                            donor.advance(offset, frame, source);
                            let Some(part) = donor.endpoint(cut, prefix, true) else {
                                return Ok(());
                            };
                            let source = if prefix {
                                &source[cut..]
                            } else {
                                &source[..=cut]
                            };
                            let hits = source.iter().filter(|row| row[2] == rows[0][0]).count();
                            let residual = if prefix {
                                &rows[hits..]
                            } else {
                                &rows[..n - hits]
                            };
                            let policy = (codec == Format::Adaptive).then_some(Policy::All);
                            let (flag, bytes, _) =
                                crate::block_codec::projected_lanes(rows, policy)?;
                            let object = if flag == 0 { 0 } else { bytes + 8 };
                            let (_, _, subject) =
                                crate::block_codec::projected_lanes(residual, policy)?;
                            let expected = part.measure(hits, object, subject);
                            let data = part.encode(
                                n,
                                hits,
                                &version.encode(rows)?,
                                &version.encode(residual)?,
                            )?;
                            let (_, cost, calls) =
                                check(&file, codec, &data, rows, 0, &mut decoded);
                            assert_eq!(expected, (data.len(), cost));
                            assert_eq!(calls, usize::from(cost != 0));
                            writeln!(
                                out,
                                "{name},{id},{kind},{},{hits},{},{cost},{calls},{}",
                                u8::from(wide),
                                data.len(),
                                crate::block_codec::crc32c(&data)
                            )
                        })
                        .unwrap();
                }
            }
            if let Some(out) = &mut profiles {
                use std::{hint::black_box, time::Instant};
                for rate in [0, 250, 500, 1000, 2000, 6000, u32::MAX] {
                    let mut expected = None;
                    let times =
                        [false, true, true, false, true, false, false, true].map(|measured| {
                            let frame = black_box(make());
                            let now = Instant::now();
                            let record = if measured {
                                frame.measured_profile(id as u32, rate)
                            } else {
                                frame.profile(id as u32, rate)
                            }
                            .unwrap();
                            let elapsed = now.elapsed().as_nanos();
                            assert_eq!(
                                *expected.get_or_insert(record),
                                record,
                                "{name} block {id} rate {rate}"
                            );
                            elapsed
                        });
                    let crc = crate::block_codec::crc32c(&expected.unwrap());
                    write!(out, "{name},{id},{rate},{crc}").unwrap();
                    for time in times {
                        write!(out, ",{time}").unwrap();
                    }
                    writeln!(out).unwrap();
                }
            }
            if let Some(out) = &mut output {
                let candidates = make().alternatives().unwrap();
                export_menu(out, &file, codec, (id, a, b), rows, &candidates);
            }
            for policy in ["budget", "balance", "slice"] {
                let mut prev = (0, usize::MAX);
                for rate in [0, 250, 500, 1000, 2000, 6000] {
                    let donors = edges
                        .as_ref()
                        .filter(|_| policy != "budget")
                        .and_then(|e| e.donors(&donor, first, last));
                    let slice = (policy == "slice" && can_slice).then(range);
                    let data = balance::Frame::new(rows, version, whole.as_deref(), donors, slice)
                        .choose(rate)
                        .unwrap();
                    let stored = data.len();
                    let (kind, source, _) = check(&file, codec, &data, rows, 0, &mut decoded);
                    assert!(stored <= local && prev.0 <= stored && prev.1 >= stored + source);
                    prev = (stored, stored + source);
                    eprintln!("{name},{id},{n},{scope},{policy},{rate},{kind},{stored},{source}");
                }
            }
        }
        if let Some(mut out) = output {
            out.flush().unwrap();
        }
    }
    if let Some(mut out) = endpoints {
        out.flush().unwrap();
    }
    if let Some(mut out) = profiles {
        out.flush().unwrap();
    }
}
