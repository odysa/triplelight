//! Test-only module installed in both temporary adapter copies by stream.py.
//! Generation and scanning are separate processes so the synthetic source
//! arrays cannot contribute to a measured scan's high-water mark.

use super::{Domains, edges};
use hdt::containers::{Bitmap, ControlInfo, Sequence};
use hdt::{dict_sect_pfc::DictSectPFC, four_sect_dict::FourSectDict};
use std::{
    fs::File,
    io::{BufReader, BufWriter, Write},
    path::PathBuf,
};

const N: usize = 1 << 24;
const P: usize = 8192;
const O: usize = 305_877_616;

fn input() -> PathBuf {
    std::env::var_os("TL_CONTROL_INPUT").unwrap().into()
}

fn repeat() -> usize {
    let n = std::env::var("TL_CONTROL_REPEAT").unwrap().parse().unwrap();
    assert!(matches!(n, 1 | 8));
    n
}

fn object(i: usize, r: usize) -> usize {
    let base = (i / r) as u64 * 10_007_197 % (O - r) as u64;
    base as usize + i % r + 1
}

#[test]
fn lists() {
    let r = repeat();
    let groups = N / r;
    let mut out = BufWriter::new(File::create_new(input()).unwrap());
    ControlInfo::bitmap_triples(1, N as u32)
        .write(&mut out)
        .unwrap();
    for (len, stride) in [(groups, P), (N, r)] {
        let mut bits = vec![0; len / 64];
        for i in (stride - 1..len).step_by(stride) {
            bits[i / 64] |= 1 << (i % 64);
        }
        Bitmap::new(&bits).write(&mut out).unwrap();
    }
    Sequence::new((0..groups).map(|i| i % P + 1).collect::<Vec<_>>())
        .write(&mut out)
        .unwrap();
    Sequence::new((0..N).map(|i| object(i, r)).collect::<Vec<_>>())
        .write(&mut out)
        .unwrap();
    out.flush().unwrap();
}

#[test]
fn scan() {
    let r = repeat();
    let subjects = N / r / P;
    let reader = BufReader::with_capacity(1 << 20, File::open(input()).unwrap());
    let domains = Domains::from_sections([0, subjects, P, O]).unwrap();
    let mut rows = edges(reader, domains, Some(N)).unwrap();
    for i in 0..N {
        let expected = [
            (i / r / P) as u32,
            (subjects + i / r % P) as u32,
            (subjects + P + object(i, r) - 1) as u32,
        ];
        assert_eq!(rows.next().unwrap().unwrap(), expected);
    }
    assert!(rows.next().is_none());
}

fn section(terms: Vec<String>) -> DictSectPFC {
    assert!(terms.windows(2).all(|pair| pair[0] < pair[1]));
    DictSectPFC::compress_iter(terms.iter().map(String::as_str), terms.len(), 16)
}

#[test]
fn graph() {
    const SHARED: usize = 256;
    const SUBJECTS: usize = 1 << 17;
    const OBJECTS: usize = 1 << 16;
    const GROUPS: usize = SUBJECTS * 8;
    const ROWS: usize = GROUPS + GROUPS / 2;

    let mut out = BufWriter::new(File::create_new(input()).unwrap());
    ControlInfo::global().write(&mut out).unwrap();
    ControlInfo::header(0).write(&mut out).unwrap();
    FourSectDict {
        shared: section((0..SHARED).map(|i| format!("urn:b{i:06}")).collect()),
        subjects: section((SHARED..SUBJECTS).map(|i| format!("urn:s{i:06}")).collect()),
        predicates: section((0..P).map(|i| format!("urn:p{i:06}")).collect()),
        objects: section(
            (SHARED..OBJECTS)
                .map(|i| {
                    if i < OBJECTS / 2 {
                        format!("\"value-α-{i:06}\"@en")
                    } else {
                        format!("urn:o{i:06}")
                    }
                })
                .collect(),
        ),
    }
    .write(&mut out)
    .unwrap();
    ControlInfo::bitmap_triples(1, ROWS as u32)
        .write(&mut out)
        .unwrap();
    Bitmap::new(&vec![0x8080808080808080; GROUPS / 64])
        .write(&mut out)
        .unwrap();
    let mut ends = vec![0; ROWS / 64];
    let mut objects = Vec::with_capacity(ROWS);
    for g in 0..GROUPS {
        objects.push(g % OBJECTS + 1);
        if g % 2 == 0 {
            objects.push(g % OBJECTS + 2);
        }
        let i = objects.len() - 1;
        ends[i / 64] |= 1 << (i % 64);
    }
    assert_eq!(objects.len(), ROWS);
    Bitmap::new(&ends).write(&mut out).unwrap();
    Sequence::new((0..GROUPS).map(|g| g % P + 1).collect::<Vec<_>>())
        .write(&mut out)
        .unwrap();
    Sequence::new(objects).write(&mut out).unwrap();
    out.flush().unwrap();
}
