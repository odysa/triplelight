//! Drive A, B and C from the same N-Triples in separate policy processes.
//! Resolve each term independently before checking exported rows and hashes.
use production::{
    Independent, Production, Shared,
    contract::{Index, ORDERS, Triple, Work},
};
use serde_json::Value;
use std::{collections::BTreeSet, env, fs, path::Path, process::Command};
use triplelight_storage::{self as backend, Dictionary, DiskSnapshot};

fn validate<I: Index>(index: &I, rows: &[Triple]) {
    let mut work = Work::default();
    for order in ORDERS {
        let mut expected = rows.to_vec();
        expected.sort_unstable_by_key(|r| order.map(|i| r[i]));
        let mut actual = Vec::new();
        index.visit(order, &[], 0, None, &mut work, &mut |r| {
            actual.push(r);
            true
        });
        assert_eq!(actual, expected);
        for r in expected.iter().step_by(103) {
            let k = order.map(|i| r[i]);
            assert_eq!(index.count(order, &k, &mut work), 1);
            assert_eq!(index.seek(order, &k[..2], k[2], &mut work), Some(*r));
        }
    }
}

fn check<I: Index>(index: I, rows: &[Triple], bytes: u64) {
    validate(&index, rows);
    let mut image = Vec::new();
    index.write(&mut image).unwrap();
    assert_eq!(image.len() as u64, bytes);
    drop(index);
    validate(&I::open(&image).unwrap(), rows);
}

fn one(root: &Path, name: &str) {
    let dir = root.join(name);
    let source = root.join("graph.nt");
    let mode = &name[..1];
    let orders = if mode == "B" {
        backend::ALL_ORDERS
    } else {
        backend::REQUIRED_ORDERS
    };
    backend::external_build::set_kept_orders(orders).unwrap();
    backend::external_build::set_build_budget_mb(64).unwrap();
    backend::external_build::force_external_build();
    backend::build_disk_snapshot_with_workers(&dir, Some(&source), 1).unwrap();
    if mode == "A" {
        production::audit_raw_pos(&dir, 64 << 20).unwrap();
    }
    let snap = DiskSnapshot::open(&dir).unwrap();
    snap.verify().unwrap();
    let set: BTreeSet<Triple> = fs::read_to_string(source)
        .unwrap()
        .lines()
        .map(|line| {
            let mut tokens = line.split_ascii_whitespace();
            let row = std::array::from_fn(|_| {
                let text = tokens.next().unwrap();
                let term = text.parse().unwrap();
                let id = snap.lookup(&term).unwrap().unwrap();
                assert_eq!(snap.resolve(id).unwrap(), term);
                id.0
            });
            assert_eq!(tokens.next(), Some("."));
            row
        })
        .collect();
    let rows: Vec<_> = set.into_iter().collect();
    drop(snap);
    streams(&dir, &rows, &root.join(format!("{name}.sample")));
    let dump = root.join(format!("{name}.spo"));
    let run = || {
        Command::new(env!("CARGO_BIN_EXE_production-dump"))
            .arg(mode)
            .arg(&dir)
            .arg(&dump)
            .output()
            .unwrap()
    };
    let result = run();
    assert!(
        result.status.success(),
        "{}",
        String::from_utf8_lossy(&result.stderr)
    );
    assert!(!run().status.success());
    let receipt: Value = serde_json::from_slice(&result.stdout).unwrap();
    assert_eq!(receipt["rows"], rows.len());
    let expected: Vec<u8> = rows
        .as_flattened()
        .iter()
        .flat_map(|id| id.to_le_bytes())
        .collect();
    assert_eq!(fs::read(&dump).unwrap(), expected);
    compare_probes(&dir, &dump, &rows);
    assert_eq!(receipt["dump_bytes"], expected.len());
    let total: u64 = fs::read_dir(&dir)
        .unwrap()
        .map(|e| e.unwrap().metadata().unwrap().len())
        .sum();
    assert_eq!(receipt["native_bytes"], total);
    assert_eq!(
        receipt["dictionary_bytes"],
        fs::metadata(dir.join("dictionary.unified")).unwrap().len()
    );
    assert_eq!(receipt["adaptive"], name == "C6");
    assert_eq!(receipt["shared_pos"], mode == "C");
    assert_eq!(receipt["references"].as_u64().unwrap() > 0, mode == "C");
    let bytes = receipt["image_bytes"].as_u64().unwrap();
    match mode {
        "A" => check(Production::attach(&dir).unwrap(), &rows, bytes),
        "B" => check(Independent::attach(&dir).unwrap(), &rows, bytes),
        "C" => check(Shared::attach(&dir).unwrap(), &rows, bytes),
        _ => unreachable!(),
    }
    terms(root, name, &dir, &rows, &receipt);
    fs::write(root.join(format!("{name}.json")), result.stdout).unwrap();
    fs::write(dir.join("stray"), "extra bytes").unwrap();
    assert!(production::dump(mode.as_bytes()[0], &dir, &mut Vec::new()).is_err());
}

#[test]
fn native_agreement() {
    if let Some(root) = env::var_os("ABC_TEST_ROOT") {
        one(Path::new(&root), &env::var("ABC_TEST_NAME").unwrap());
        return;
    }
    let root = env::temp_dir().join(format!("abc-native-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let mut source = String::from("<urn:x> <urn:edge> <urn:x-> .\n<urn:x-> <urn:edge> <urn:x> .\n");
    source.push_str("_:b <urn:edge> \"02\"^^<http://www.w3.org/2001/XMLSchema#integer> .\n");
    source.push_str("_:b <urn:edge> \"bonjour\"@fr .\n");
    // Both hot objects cross the output buffer boundary.
    for i in 0..4113 {
        let row =
            format!("<urn:s:{i:04}> <urn:a> <urn:alpha> .\n<urn:s:{i:04}> <urn:b> <urn:beta> .\n");
        source.push_str(&row);
        if i % 7 == 0 {
            source.push_str(&row);
        }
    }
    fs::write(root.join("graph.nt"), source).unwrap();
    let mut previous: Option<Value> = None;
    for name in ["A", "B", "C", "C6"] {
        let output = Command::new(env::current_exe().unwrap())
            .args(["--exact", "native_agreement", "--nocapture"])
            .env("ABC_TEST_ROOT", &root)
            .env("ABC_TEST_NAME", name)
            .env(
                "TL_SHARED_POS",
                if name.starts_with('C') {
                    "share"
                } else {
                    "off"
                },
            )
            .env("TL_ADAPTIVE", if name == "C6" { "all" } else { "off" })
            .env("TRIPLELIGHT_TRACE_DERIVED", "1")
            .env("TRIPLELIGHT_TRACE_BLOCK_CACHE", "1")
            .output()
            .unwrap();
        assert!(
            output.status.success(),
            "{}\n{}",
            String::from_utf8_lossy(&output.stdout),
            String::from_utf8_lossy(&output.stderr)
        );
        let receipt: Value =
            serde_json::from_slice(&fs::read(root.join(format!("{name}.json"))).unwrap()).unwrap();
        if let Some(prev) = &previous {
            for k in [
                "rows",
                "dictionary_bytes",
                "dictionary_sha256",
                "dump_sha256",
                "dump_bytes",
            ] {
                assert_eq!(receipt[k], prev[k], "{k} disagreement on {name}");
            }
        }
        println!("{name}: {receipt}");
        previous = Some(receipt);
    }
    fs::remove_dir_all(root).unwrap();
}

fn terms(root: &Path, name: &str, dir: &Path, rows: &[Triple], receipt: &Value) {
    use production::Terms;
    assert!(matches!(Terms::open(dir,receipt),Err(e) if e.kind()==std::io::ErrorKind::Unsupported));
    let stripped = root.join(format!("{name}-terms"));
    fs::create_dir(&stripped).unwrap();
    for file in ["MANIFEST", "dictionary.unified"] {
        fs::copy(dir.join(file), stripped.join(file)).unwrap();
    }
    let handles = Terms::open(&stripped, receipt).unwrap();
    let index = Shared::build(rows);
    assert_eq!(handles.rows(), rows.len() as u64);
    handles.verify_relation(&index).unwrap();
    assert!(handles.verify_relation(&Shared::build(&rows[1..])).is_err());
    let snap = DiskSnapshot::open(dir).unwrap();
    let sample: Vec<_> = rows
        .as_flattened()
        .iter()
        .step_by(7)
        .copied()
        .rev()
        .map(triplelight_core::model::TermId)
        .collect();
    let mut found = vec![false; sample.len()];
    handles
        .with_terms(&sample, &mut |i, term| {
            assert!(!std::mem::replace(&mut found[i], true));
            assert_eq!(term.into_owned(), snap.resolve(sample[i]).unwrap());
        })
        .unwrap();
    assert!(found.into_iter().all(|b| b));
    for id in sample {
        let term = handles.resolve(id).unwrap();
        assert_eq!(handles.lookup(&term).unwrap(), Some(id));
    }
    for text in ["", "a", "\"02\"", "zz"] {
        for strict in [true, false] {
            assert_eq!(
                handles.literal_text_bound(text, strict).unwrap(),
                snap.literal_text_bound(text, strict).unwrap()
            );
        }
    }
    assert!(handles.cache_trace().is_some());
    drop(handles);
    let mut bad = receipt.clone();
    bad["dictionary_sha256"] = "00".repeat(32).into();
    assert!(Terms::open(&stripped, &bad).is_err());
    let mut bad = receipt.clone();
    bad["dump_sha256"] = "ab".repeat(32).into();
    assert!(
        Terms::open(&stripped, &bad)
            .unwrap()
            .verify_relation(&index)
            .is_err()
    );
    let p = stripped.join("MANIFEST");
    let mut bytes = fs::read(&p).unwrap();
    bytes[12] ^= 1;
    fs::write(&p, bytes).unwrap();
    assert!(Terms::open(&stripped, receipt).is_err());
}

fn streams(dir: &Path, rows: &[Triple], sample: &Path) {
    use sha2::{Digest, Sha256};
    let hex = |data: &[u8]| {
        Sha256::digest(data)
            .iter()
            .map(|b| format!("{b:02x}"))
            .collect::<String>()
    };
    let n = rows.len();
    let k = 213_usize;
    let encode = |rows: Vec<Triple>| {
        rows.into_iter()
            .flatten()
            .flat_map(u64::to_le_bytes)
            .collect::<Vec<_>>()
    };
    let run = |order: &str, take: bool| {
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_production-feed"));
        cmd.arg(order).arg(dir);
        if take {
            cmd.arg(k.to_string()).arg(sample);
        }
        cmd.output().unwrap()
    };
    assert!(!run("pos", true).status.success());
    assert!(!sample.exists());
    for order in ["spo", "pos", "pso", "osp", "sop", "ops"] {
        let spo = order == "spo";
        let grouped = matches!(order, "sop" | "ops");
        let mut expected = Vec::new();
        let mut source = Vec::new();
        for &[s, p, o] in rows {
            expected.push(match order {
                "spo" => [s, p, o],
                "pos" => [p, o, s],
                "pso" => [p, s, o],
                "osp" => [o, s, p],
                "sop" => {
                    source.push([s, p, o]);
                    [s, o, p]
                }
                "ops" => {
                    source.push([o, s, p]);
                    [o, p, s]
                }
                _ => unreachable!(),
            });
        }
        expected.sort();
        let peak = expected
            .chunk_by(|a, b| a[0] == b[0])
            .map(|g| g.len())
            .max()
            .unwrap();
        let result = if grouped {
            assert!(!run(order, false).status.success());
            let regroup = |cap: usize| {
                Command::new(env!("CARGO_BIN_EXE_production-feed"))
                    .arg(order)
                    .arg(dir)
                    .arg("--regroup")
                    .arg(cap.to_string())
                    .output()
                    .unwrap()
            };
            let failed = regroup(16 * peak - 1);
            assert!(!failed.status.success());
            assert!(serde_json::from_slice::<Value>(&failed.stderr).is_err());
            regroup(16 * peak)
        } else {
            run(order, spo)
        };
        assert!(
            result.status.success(),
            "{}",
            String::from_utf8_lossy(&result.stderr)
        );
        assert_eq!(result.stdout, encode(expected));
        let receipt: Value = serde_json::from_slice(&result.stderr).unwrap();
        assert_eq!(receipt["order"], order);
        assert_eq!(receipt["rows"], n);
        assert_eq!(receipt["sha256"], hex(&result.stdout));
        if grouped {
            let bill = &receipt["regroup"];
            assert_eq!(receipt["schema"], "native-regroup-v1");
            assert_eq!(
                receipt["source_order"],
                if order == "sop" { "spo" } else { "osp" }
            );
            source.sort();
            let mut sorts = 0;
            let mut sorted = 0;
            let mut groups = 0;
            for group in source.chunk_by(|a, b| a[0] == b[0]) {
                groups += 1;
                if group
                    .windows(2)
                    .any(|w| (w[0][2], w[0][1]) > (w[1][2], w[1][1]))
                {
                    sorts += 1;
                    sorted += group.len();
                }
            }
            assert_eq!(receipt["source_sha256"], hex(&encode(source)));
            assert_eq!(
                bill,
                &serde_json::json!({
                    "peak_pairs":peak,"groups":groups,"grant_bytes":16*peak,
                    "pair_bytes":16,"reserved_bytes":16*peak,"sorted_groups":sorts,
                    "sorted_rows":sorted,"scratch_file_bytes":0
                })
            );
            continue;
        }
        assert_eq!(receipt["schema"], "native-feed-v1");
        if spo {
            let part: Vec<_> = (1..=k)
                .map(|i| rows[(i * n - n / 2).div_ceil(k) - 1])
                .collect();
            let kept = fs::read(sample).unwrap();
            assert_eq!(kept, encode(part));
            assert_eq!(receipt["sample"], k);
            assert_eq!(receipt["sample_sha256"], hex(&kept));
            assert!(!run("spo", true).status.success());
            assert_eq!(kept, fs::read(sample).unwrap());
        } else {
            assert_eq!(receipt["sample"], 0);
            assert!(receipt["sample_sha256"].is_null());
        }
    }
}

/// Validate the actual storage path and the independent sequential oracle
/// on each base, including derived orders and the shared POS variants.
fn compare_probes(dir: &Path, dump: &Path, rows: &[Triple]) {
    use std::fs::File;
    let binary = env!("CARGO_BIN_EXE_native-probes");
    let trace = dump.with_extension("probes");
    let mut data = Vec::new();
    for i in [0, rows.len() / 3, rows.len() / 2, rows.len() - 1] {
        let [s, p, o] = rows[i];
        data.extend(
            [s, p, o, o ^ (1 << 62)]
                .into_iter()
                .flat_map(u64::to_le_bytes),
        );
    }
    fs::write(&trace, &data).unwrap();
    let truth = Command::new(binary)
        .arg("truth")
        .arg(&trace)
        .arg(rows.len().to_string())
        .stdin(File::open(dump).unwrap())
        .output()
        .unwrap();
    let disk = Command::new(binary)
        .arg("disk")
        .arg(&trace)
        .arg(dir)
        .output()
        .unwrap();
    let parse = |output: std::process::Output| {
        assert!(
            output.status.success(),
            "{}",
            String::from_utf8_lossy(&output.stderr)
        );
        String::from_utf8(output.stdout)
            .unwrap()
            .lines()
            .map(|line| serde_json::from_str::<Value>(line).unwrap())
            .collect::<Vec<_>>()
    };
    let mut observed = parse(disk);
    for row in &mut observed {
        assert!(
            row.as_object_mut()
                .unwrap()
                .remove("ns")
                .unwrap()
                .is_number()
        );
    }
    assert_eq!(observed.len(), 120);
    assert_eq!(observed, parse(truth));
}
