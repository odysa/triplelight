//! Writer switches are process-local. Always reopen with the writer disabled.
use std::{env, fs, path::Path, process::Command};
const ORDERS: [&str; 4] = ["spo", "pso", "pos", "osp"];
const PATTERN: &str = "SELECT ?s WHERE { ?s <urn:p> <urn:o> } ORDER BY ?s";

fn isolated(program: impl AsRef<std::ffi::OsStr>) -> Command {
    let mut command = Command::new(program);
    for key in [
        "TL_SLIM_V5",
        "TL_SLIM_READ",
        "TL_SLIM_RANGES",
        "TL_FAST_V5",
        "TL_SHARED_POS",
        "TL_ADAPTIVE",
        "TL_CRJ_FRAME",
    ] {
        command.env_remove(key);
    }
    command
}

fn cli(action: &str, path: &Path) -> Command {
    let mut command = isolated(env!("CARGO_BIN_EXE_triplelight"));
    command.arg(action).arg(path);
    command
}

fn run(command: &mut Command) -> Vec<u8> {
    let result = command.output().unwrap();
    assert!(
        result.status.success(),
        "{command:?}: {} {}",
        String::from_utf8_lossy(&result.stderr),
        String::from_utf8_lossy(&result.stdout)
    );
    result.stdout
}

fn build(input: &Path, dir: &Path, options: &[(&str, &str)], orders: &str) {
    let mut command = cli("build-disk", input);
    command
        .arg(dir)
        .args(["--parallel-load=1", "--build-external", orders]);
    for &(key, value) in options {
        command.env(key, value);
    }
    run(&mut command);
    run(&mut cli("verify", dir));
}

fn read(dir: &Path, order: &str) -> Vec<u8> {
    fs::read(dir.join(order)).unwrap()
}

// A 24-byte header and 32-byte digest surround the frames and directory.
fn payload(bytes: &[u8], directory: u64) -> &[u8] {
    &bytes[24..bytes.len() - 32 - directory as usize]
}

#[test]
fn compact_directories_keep_v5_frames_and_reopen_without_flags() {
    let root = env::temp_dir().join(format!("triplelight-slim-orders-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let input = root.join("rows.nt");
    let mut rows: Vec<_> = (0..773)
        .map(|i| format!("<urn:s{i:04}> <urn:p> <urn:o> .\n"))
        .collect();
    for direction in ["forward", "backward"] {
        fs::write(&input, rows.concat()).unwrap();
        let dir = root.join(direction);
        fs::create_dir(&dir).unwrap();
        let ordinary = dir.join("ordinary");
        build(&input, &ordinary, &[], "--orders=4");
        let expected = run(cli("query", &input).arg(PATTERN).arg("--parallel-load=1"));
        assert!(expected.windows(9).any(|w| w == b"urn:s0772"));
        // Four POS fences with the same pair, three elided prefixes.
        for (name, magic, size) in [
            ("literal", b"TLSDIR01", 70),
            ("repeat", b"TLSDIR02", 46),
            ("offsets", b"TLSDIR03", 48),
        ] {
            let out = dir.join(name);
            build(&input, &out, &[("TL_SLIM_V5", name)], "--orders=4");
            assert_eq!(
                read(&ordinary, "dictionary.unified"),
                read(&out, "dictionary.unified")
            );
            assert_ne!(read(&ordinary, "MANIFEST"), read(&out, "MANIFEST"));
            for order in ORDERS {
                let v5 = read(&ordinary, order);
                let slim = read(&out, order);
                assert_eq!(&v5[..8], b"RDFIDX05");
                assert_eq!(&slim[..8], if order == "pos" { magic } else { b"TLSDIR01" });
                assert_eq!(&slim[8..16], &773u64.to_le_bytes());
                let length = if order == "pos" { size } else { 70u64 };
                assert_eq!(&slim[16..24], &length.to_le_bytes());
                assert_eq!(payload(&v5, 4 * 36), payload(&slim, length));
            }
            for mode in [
                None,
                Some("fold"),
                Some("group"),
                Some("cuts"),
                Some("both"),
                Some("unknown"),
            ] {
                let mut query = cli("query", &out);
                if let Some(mode) = mode {
                    query.env("TL_SLIM_READ", mode).env("TL_SLIM_RANGES", "1");
                }
                assert_eq!(
                    run(query.arg(PATTERN).arg("--disk")),
                    expected,
                    "{direction}/{name}/{mode:?}"
                );
            }
        }
        rows.reverse();
    }
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn other_layouts_take_precedence_over_a_compact_request() {
    let root = env::temp_dir().join(format!("triplelight-slim-other-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let input = root.join("rows.nt");
    fs::write(&input, "<urn:s> <urn:p> <urn:o> .\n").unwrap();
    for (name, key, value, orders) in [
        ("unknown", "TL_SLIM_V5", "invalid", "--orders=4"),
        ("six", "TL_SLIM_V5", "offsets", "--orders=6"),
        ("adaptive", "TL_ADAPTIVE", "all", "--orders=4"),
        ("stratified", "TL_ADAPTIVE", "stratified", "--orders=4"),
        ("lag", "TL_ADAPTIVE", "lag", "--orders=4"),
        ("shared", "TL_SHARED_POS", "share", "--orders=4"),
        ("transpose", "TL_SHARED_POS", "transpose", "--orders=4"),
    ] {
        let base = root.join(format!("{name}-base"));
        let other = root.join(name);
        let switches = [("TL_SLIM_V5", "offsets"), (key, value)];
        build(
            &input,
            &base,
            if key == "TL_SLIM_V5" {
                &[]
            } else {
                &switches[1..]
            },
            orders,
        );
        build(&input, &other, &switches, orders);
        for entry in fs::read_dir(&base).unwrap() {
            let entry = entry.unwrap();
            let file = entry.file_name();
            assert_eq!(
                fs::read(other.join(&file)).unwrap(),
                fs::read(entry.path()).unwrap(),
                "{name}/{file:?}"
            );
        }
    }
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn graph_catalog_keeps_ordinary_directories_after_compaction() {
    use triplelight::{embedded::Database, storage::DiskSnapshot};
    if env::var_os("SLIM_COMPACTION_TEST").is_none() {
        let mut child = isolated(env::current_exe().unwrap());
        child
            .env("SLIM_COMPACTION_TEST", "1")
            .env("TL_SLIM_V5", "offsets");
        let test = std::thread::current();
        let result = run(child.arg("--exact").arg(test.name().unwrap()));
        assert!(String::from_utf8(result).unwrap().contains("1 passed"));
        return;
    }
    let root = env::temp_dir().join(format!("triplelight-slim-graph-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    for (kind, extra) in [
        ("default", ""),
        ("empty", "CREATE GRAPH <urn:g>"),
        (
            "named",
            "INSERT DATA { GRAPH <urn:g> { <urn:s> <urn:p> <urn:o> } }",
        ),
    ] {
        let dir = root.join(kind);
        let db = Database::open(&dir).unwrap();
        db.update("INSERT DATA { <urn:s> <urn:p> <urn:o> }")
            .unwrap();
        if !extra.is_empty() {
            db.update(extra).unwrap();
        }
        db.compact().unwrap();
        drop(db);
        let base = dir.join("base-1");
        DiskSnapshot::open(&base).unwrap().verify().unwrap();
        for order in ORDERS {
            let magic = match (kind, order) {
                ("default", "pos") => b"TLSDIR03",
                ("default", _) => b"TLSDIR01",
                _ => b"RDFIDX05",
            };
            assert_eq!(&read(&base, order)[..8], magic, "{kind}/{order}");
        }
    }
    fs::remove_dir_all(root).unwrap();
}

#[cfg(feature = "rdf-12")]
#[test]
fn directional_literals_keep_ordinary_directories() {
    let root = env::temp_dir().join(format!("triplelight-slim-12-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let input = root.join("rows.nt");
    fs::write(&input, "<urn:s> <urn:p> \"hello\"@en--ltr .\n").unwrap();
    let out = root.join("base");
    build(&input, &out, &[("TL_SLIM_V5", "offsets")], "--orders=4");
    assert_eq!(&read(&out, "MANIFEST")[..8], b"RDFSNAP7");
    for order in ORDERS {
        assert_eq!(&read(&out, order)[..8], b"RDFIDX05");
    }
    fs::remove_dir_all(root).unwrap();
}
