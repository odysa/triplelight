use super::*;
use crate::contract::{Index, Work, ORDERS};
use crate::radical::{CycleCheck, Validation};
use std::collections::BTreeSet;
use std::fs::OpenOptions;
use std::io::Read;
use std::sync::atomic::{AtomicUsize, Ordering};

fn temporary() -> File {
    static NEXT: AtomicUsize = AtomicUsize::new(0);
    let path = std::env::temp_dir().join(format!(
        "wire-{}-{}",
        std::process::id(),
        NEXT.fetch_add(1, Ordering::Relaxed)
    ));
    let file = OpenOptions::new()
        .create_new(true)
        .read(true)
        .write(true)
        .open(&path)
        .unwrap();
    std::fs::remove_file(path).unwrap();
    file
}

fn compare(mut spo: Vec<Triple>, cap: usize, all_orders: bool) -> WireWork {
    spo.sort_unstable();
    let mut pos = spo.clone();
    pos.dedup();
    let starts = pos.iter().map(|t| t[0]).collect::<BTreeSet<_>>().len();
    let predicates = pos.iter().map(|t| t[1]).collect::<BTreeSet<_>>().len();
    pos.sort_unstable_by_key(|&[s, p, o]| [p, o, s]);
    let left = || spo.iter().copied().map(Ok);
    let right = || pos.iter().copied().map(Ok);
    let plan = WirePlan::new(pos.len().max(1), starts.max(1), predicates.max(1), cap).unwrap();
    let mut file = temporary();
    let work = Relation::migrate_wire(left(), right(), &mut file, plan, plan.required()).unwrap();
    let (plain, old) = Relation::migrate(left(), right(), cap).unwrap();
    let mut expected = Vec::new();
    plain.write(&mut expected).unwrap();
    drop(plain);
    file.rewind().unwrap();
    let mut image = Vec::new();
    file.read_to_end(&mut image).unwrap();
    assert_eq!(image.len(), expected.len());
    assert_eq!(image.iter().zip(&expected).position(|(x, y)| x != y), None);
    assert_eq!(work.bytes, image.len() as u64);
    assert!(work.bytes <= plan.required()[1]);
    assert_eq!(work.build.counts.source, spo.len() as u64);
    assert_eq!(work.build.pos_source, pos.len() as u64);
    assert_eq!(work.build.counts.predicates, predicates);
    assert_eq!(work.build.lookup_bytes, old.lookup_bytes);
    // An independently checked layout must not depend on how its
    // envelope was obtained. Exercise the write guard on every fixture.
    let measured = receipt(&spo, &pos, cap, &old);
    assert_eq!(measured.required()[0], plan.required()[0]);
    assert!(measured.required()[1] <= plan.required()[1]);
    let mut guarded = temporary();
    let bounded =
        Relation::migrate_wire(left(), right(), &mut guarded, measured, measured.required())
            .unwrap();
    assert_eq!(
        (bounded.bytes, bounded.moved, bounded.object_reads),
        (work.bytes, work.moved, work.object_reads)
    );
    guarded.rewind().unwrap();
    let mut actual = vec![];
    guarded.read_to_end(&mut actual).unwrap();
    assert_eq!(actual.len(), image.len());
    assert!(actual == image);
    assert_eq!(work.build.counts.labels, old.counts.labels);
    assert!(work.object_reads >= work.moved);
    assert!(work.object_reads <= work.moved + 8 * predicates.saturating_sub(1) as u64);
    file.rewind().unwrap();
    let (db, _) =
        Relation::open_reader_with(&mut file, work.bytes, Validation::Ready, CycleCheck::Walk)
            .unwrap();
    spo.dedup();
    if all_orders {
        for order in ORDERS {
            spo.sort_unstable_by_key(|t| order.map(|k| t[k]));
            let mut expected = spo.iter();
            db.visit(order, &[], 0, None, &mut Work::default(), &mut |t| {
                assert_eq!(expected.next(), Some(&t));
                true
            });
            assert_eq!(expected.next(), None);
        }
    }
    work
}

#[test]
fn all_binary_digraphs_cover_permutations_and_restart_giants() {
    for graph in 0..512 {
        let mut rows = Vec::new();
        for j in 0..9 {
            if graph & (1 << j) != 0 {
                let row = [
                    [0, 2, u64::MAX][j / 3],
                    (j % 2) as u64,
                    [u64::MAX, 1, 0][j % 3],
                ];
                rows.extend([row, row]);
            }
        }
        for cap in [1, 3] {
            compare(rows.clone(), cap, true);
        }
    }
}

#[test]
fn full_and_partial_words_in_every_extent() {
    for width in 0..=64 {
        let high = if width == 0 { 0 } else { 1u64 << (width - 1) };
        let mut rows = Vec::new();
        for s in [0, 3, 7, 8] {
            for p in [0, high] {
                for j in 0..17 {
                    let o = (j as u64).saturating_mul(high / 16).min(high);
                    rows.push([s, p, o]);
                }
                rows.push([s, p, high]);
            }
        }
        let result = compare(rows, 65536, true);
        assert_eq!(result.moved == 0, width == 0);
    }
}

#[test]
fn overlapping_move_and_interleaved_multiwindow_merge() {
    // P is small. O is larger than the relocation buffer, and the
    // displacement is less than one buffer. Runs begin inside words.
    let rows = (0..210_007)
        .map(|i| [0, i % 5, if i < 5 { 0 } else { (1u64 << 62) + i / 5 }])
        .collect();
    let work = compare(rows, 65536, false);
    assert!(work.moved > SECTION as u64);
    assert!(work.object_reads > work.moved);
    assert!(work.refills > 5);
    assert_eq!(work.build.counts.giant_stars, 1);
}

#[test]
fn inventory_boundaries_reject_before_reads() {
    let plan = WirePlan::new(32, 8, 2, 3).unwrap();
    let [ram, disk] = plan.required();
    let mut file = temporary();
    let no_input = || std::iter::from_fn(|| panic!("unexpected read"));
    for credit in [[ram - 1, disk], [ram, disk - 1]] {
        let e =
            Relation::migrate_wire(no_input(), no_input(), &mut file, plan, credit).unwrap_err();
        assert_eq!(e.kind(), io::ErrorKind::Unsupported);
        assert_eq!(file.metadata().unwrap().len(), 0);
    }
    file.write_all(b"kept").unwrap();
    let e = Relation::migrate_wire(no_input(), no_input(), &mut file, plan, plan.required())
        .unwrap_err();
    assert_eq!(e.kind(), io::ErrorKind::AlreadyExists);
    file.rewind().unwrap();
    let mut old = String::new();
    file.read_to_string(&mut old).unwrap();
    assert_eq!(old, "kept");
    for (n, s, p, b) in [
        (0, 1, 1, 1),
        (1, 2, 1, 1),
        (1, 1, 2, 1),
        (2, 1, 1, 0),
        (1, 1, 1, 1 << 21),
        (usize::MAX, 1, 1, 1),
    ] {
        assert!(WirePlan::new(n, s, p, b).is_err());
    }
    let big = u32::MAX as usize;
    for s in [1, big] {
        let _ = WirePlan::new(big, s, big, 1 << 20).unwrap().required();
    }
}

#[test]
fn declared_dimension_and_input_errors_are_explicit() {
    let data = [[0, 0, 0], [0, 0, 0], [0, 1, 3], [7, 1, 1]];
    let pos = [data[0], data[3], data[2]];
    let left = || data.into_iter().map(Ok);
    let right = || pos.into_iter().map(Ok);
    for (n, s, p) in [(2, 2, 2), (3, 1, 2), (3, 2, 1)] {
        let plan = WirePlan::new(n, s, p, 1).unwrap();
        let e = Relation::migrate_wire(left(), right(), &mut temporary(), plan, plan.required())
            .unwrap_err();
        assert_eq!(e.kind(), io::ErrorKind::Unsupported);
    }
    let plan = WirePlan::new(3, 2, 2, 1).unwrap();
    let error = || Err(io::Error::other("cut input"));
    let e = Relation::migrate_wire(
        left().chain([error()]),
        right(),
        &mut temporary(),
        plan,
        plan.required(),
    )
    .unwrap_err();
    assert_eq!(e.to_string(), "cut input");
    let e = Relation::migrate_wire(
        left(),
        right().chain([error()]),
        &mut temporary(),
        plan,
        plan.required(),
    )
    .unwrap_err();
    assert_eq!(e.to_string(), "cut input");
    assert!(Relation::migrate_wire(
        left(),
        right().rev(),
        &mut temporary(),
        plan,
        plan.required()
    )
    .is_err());
    assert!(Relation::migrate_wire(
        left(),
        right().take(2),
        &mut temporary(),
        plan,
        plan.required()
    )
    .is_err());
}

fn receipt(spo: &[Triple], pos: &[Triple], cap: usize, report: &MigrationWork) -> WirePlan {
    let c = &report.counts;
    let extent = |axis: usize| {
        let mut vals = pos.iter().map(|v| v[axis]);
        match vals.next() {
            None => 0,
            Some(first) => {
                let (lo, hi) = vals.fold((first, first), |(a, b), v| (a.min(v), b.max(v)));
                hi - lo
            }
        }
    };
    let n = pos.len();
    let posting = pos
        .chunk_by(|a, b| a[1..] == b[1..])
        .map(|q| q.len())
        .max()
        .unwrap_or(0);
    let p = pos.chunk_by(|a, b| a[1] == b[1]).count();
    let a=format!("source={} rows={n} cap={cap} subjects={} max_degree={} batches=0 giants={} giant_rows=0 tokens={} heads={} provisional=0 extensions=0 patches=0 span={} spill={} s_range={} p_range={} o_range={}",spo.len(),c.subjects,report.largest_star,c.giant_stars,c.tokens,c.heads,report.longest_span,24*c.tokens,extent(0),extent(1),extent(2));
    let b = format!(
        "source={n} rows={n} predicates={p} labels={} max_posting={posting}",
        c.labels
    );
    WirePlan::from_census(cap, a.as_bytes(), b.as_bytes()).unwrap()
}

#[test]
fn write_guard_is_a_length_limit_even_with_holes_rewrites_and_overlaps() {
    let mut file = temporary();
    let mut target = Bounded::new(&mut file, 32);
    target.write_all(&[1u8; 24]).unwrap();
    target.seek(SeekFrom::Start(31)).unwrap();
    assert!(target.write_all(&[2u8; 2]).is_err());
    assert_eq!(target.length().unwrap(), 24);
    target.write_all(&[3u8]).unwrap();
    target.rewind().unwrap();
    target.write_all(&[4u8; 16]).unwrap();
    target.seek(SeekFrom::End(1)).unwrap();
    assert!(target.write_all(&[5]).is_err());
    assert_eq!(target.length().unwrap(), 32);
    target.rewind().unwrap();
    let mut data = Vec::new();
    target.read_to_end(&mut data).unwrap();
    assert_eq!(
        data,
        [vec![4; 16], vec![1; 8], vec![0; 7], vec![3]].concat()
    );
}

const LEFT:&str="source=3 rows=3 cap=3 subjects=3 max_degree=1 batches=1 giants=0 giant_rows=0 tokens=2 heads=2 provisional=2 extensions=0 patches=0 span=2 spill=48 s_range=2 p_range=0 o_range=5";
const RIGHT: &str = "source=3 rows=3 predicates=1 labels=2 max_posting=2";

fn parse(a: &str, b: &str) -> io::Result<WirePlan> {
    WirePlan::from_census(3, a.as_bytes(), b.as_bytes())
}

#[test]
fn bounded_plan_refuses_contradictions_and_checks_actual_dimensions() {
    for a in [
        format!("{LEFT} rows=3"),
        format!("{LEFT} extra=3"),
        format!("{}{LEFT}", " ".repeat(4096)),
        LEFT.replace("cap=3", "cap=4"),
        LEFT.replace("p_range=0", "p_range=+0"),
        LEFT.replace("subjects=3", "subjects=0"),
        LEFT.replace("span=2", "span=3"),
        LEFT.replace("o_range=5", "o_range=18446744073709551616"),
    ] {
        assert!(parse(&a, RIGHT).is_err());
    }
    assert!(parse(LEFT, &RIGHT.replace("rows=3", "rows=2")).is_err());
    let rows = [[1, 7, 8], [2, 7, 8], [3, 7, 13]];
    let make = || rows.into_iter().map(Ok);
    let p = parse(LEFT, RIGHT).unwrap();
    let [m, d] = p.required();
    for budget in [[m - 1, d], [m, d - 1]] {
        let absent = || std::iter::from_fn(|| panic!("preflight consumed a graph"));
        let mut f = temporary();
        assert!(Relation::migrate_wire(absent(), absent(), &mut f, p, budget).is_err());
        assert_eq!(f.metadata().unwrap().len(), 0);
    }
    let mut f = temporary();
    let ok = Relation::migrate_wire(make(), make(), &mut f, p, [m, d]).unwrap();
    assert!(ok.bytes <= d);
    for prior in [
        parse(&LEFT.replace("s_range=2", "s_range=5"), RIGHT),
        parse(&LEFT.replace("o_range=5", "o_range=6"), RIGHT),
        parse(&LEFT.replace("source=3", "source=4"), RIGHT),
        parse(LEFT, &RIGHT.replace("source=3", "source=4")),
        parse(&LEFT.replace("heads=2", "heads=1"), RIGHT),
    ] {
        let prior = prior.unwrap();
        let mut f = temporary();
        assert!(Relation::migrate_wire(make(), make(), &mut f, prior, prior.required()).is_err());
        assert!(f.metadata().unwrap().len() <= prior.required()[1]);
    }
}

#[test]
fn full_width_receipt_arithmetic_never_wraps_on_extreme_fields() {
    let n = u32::MAX as u64;
    let top = u64::MAX;
    let a=format!("source={n} rows={n} cap=3 subjects={n} max_degree=1 batches=1 giants=0 giant_rows=0 tokens={n} heads={n} provisional={n} extensions=0 patches=0 span=1 spill={} s_range={top} p_range={top} o_range={top}",24*n);
    let b = format!("source={n} rows={n} predicates={n} labels={n} max_posting=1");
    let plan = parse(&a, &b).unwrap();
    let [ram, bytes] = plan.required();
    assert!(ram > 0 && bytes > 0);
    assert!(parse(&a.replace(&format!("rows={n}"), &format!("rows={top}")), &b).is_err());
}

mod catalog;
