//! Execute parsed SELECT requests on existing, unmodified WAL snapshots.
//! Per-process wall and resident memory accounting is performed by the caller.
use std::fs::{self, File};
use std::io::Write;
use std::path::Path;
use std::time::Instant;
use triplelight::exec::{query, results::serialize};
use triplelight::storage::DiskBase;
use triplelight::store::Store;
fn main() {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    assert_eq!(args.len(), 4);
    let (images, root, out) = (
        Path::new(&args[0]),
        Path::new(&args[1]),
        Path::new(&args[2]),
    );
    let block: usize = args[3].to_str().unwrap().parse().unwrap();
    fs::create_dir(out).unwrap();
    let families = ["ordered", "set", "bag", "full"];
    let queries = families.map(|n| fs::read_to_string(root.join(format!("{n}.rq"))).unwrap());
    let cases: Vec<_> = fs::read_to_string(root.join("jobs.tsv"))
        .unwrap()
        .lines()
        .filter_map(|line| {
            let mut it = line.split('\t');
            let name = it.next().unwrap();
            (it.next() == Some("ordered")).then(|| name.to_owned())
        })
        .collect();
    assert_eq!(cases.len(), 30);
    println!("case\tpos\topen_ns\tpass\tj\tfamily\tquery_ns\tencode_ns\tbytes");
    for step in 0..cases.len() {
        let idx = if block % 2 == 0 {
            step
        } else {
            cases.len() - step - 1
        };
        let case = &cases[(idx + 7 * block) % cases.len()];
        assert!(case.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-'));
        let db = images.join(case).join("db");
        let mut receipts = Vec::with_capacity(12);
        let t = Instant::now();
        let s = Store::open_read_only_with(db, Box::new(DiskBase { workers: 1 })).unwrap();
        let image = s.snapshot();
        let start = t.elapsed().as_nanos();
        for pass in 0..3 {
            for j in 0..4 {
                let n = (j + pass + block + step) % 4;
                let t = Instant::now();
                let answer = query(image.as_ref(), &queries[n]).unwrap();
                let elapsed = t.elapsed().as_nanos();
                let e = Instant::now();
                let text = serialize(&answer).1;
                let written = e.elapsed().as_nanos();
                receipts.push((pass, j, n, elapsed, written, text));
            }
        }
        drop(image);
        drop(s);
        for (pass, j, n, elapsed, written, text) in receipts {
            let name = families[n];
            println!(
                "{case}\t{step}\t{start}\t{pass}\t{j}\t{name}\t{elapsed}\t{written}\t{}",
                text.len()
            );
            let mut f = File::create_new(out.join(format!("{case}.{name}.{pass}.json"))).unwrap();
            f.write_all(text.as_bytes()).unwrap();
            f.flush().unwrap();
        }
    }
}
