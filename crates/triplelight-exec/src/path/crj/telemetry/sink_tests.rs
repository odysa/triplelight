//! Private transcript failure must not alter the answer bag.
use super::super::{Crj, Row, protocol::Plateau};
use super::{Config, Mode, TermId, Walk, tape_tests::Files};
use crate::{Interrupt, MemoryBudget, bgp::sorted_probe_tests::Triples};
use std::fs;

fn new_file(path: &std::path::Path) -> fs::File {
    let mut options = fs::OpenOptions::new();
    options.write(true).create_new(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.mode(0o600);
    }
    options.open(path).unwrap()
}

fn mode() -> Mode {
    Mode::Plateau {
        meeting: true,
        cutoff: Plateau::Two,
    }
}

fn attempt(cfg: &Config, bytes: u64, stop: Option<&Interrupt>) -> bool {
    let g = Triples::new(&[[101, 8, 102], [103, 8, 104]]);
    let walk = Walk {
        predicate: Some(TermId(8)),
        reverse: false,
        zero: false,
        once: false,
    };
    // Distinguish duplicates by their payload. The middle demand is false.
    let input: Vec<Row> = [(101, 102, 7), (101, 104, 8), (101, 102, 9)]
        .map(|(s, t, v)| vec![TermId(s), TermId(t), TermId(v)])
        .into();
    let mut rows = input.clone();
    let budget = MemoryBudget::new(bytes);
    let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        let run = Crj::new(&g, walk, cfg, Some(&budget), 0, stop).unwrap();
        run.replay(&mut rows, (0, 1))
    }));
    assert_eq!(budget.used(), 0);
    if stop.is_some() {
        assert!(result.unwrap_err().is::<crate::limits::Interrupted>());
        assert_eq!(rows, input);
        return false;
    }
    let ok = result.unwrap();
    if ok {
        assert_eq!(rows, [input[0].clone(), input[2].clone()]);
    } else {
        assert_eq!(rows, input);
    }
    ok
}

fn log(cfg: &Config) -> String {
    fs::read_to_string(cfg.log.as_ref().unwrap()).unwrap()
}

#[test]
fn refused_and_aborted_attempts_never_publish_a_private_prefix() {
    let files = Files::new();
    let cfg = files.config(mode());
    let tape = cfg.trace.as_ref().unwrap();
    assert!(attempt(&cfg, 1 << 20, None));
    let before = fs::read(tape).unwrap();
    assert_eq!(before.iter().filter(|&&b| b == b'\n').count(), 1);
    assert!(!attempt(&cfg, 1, None));
    assert_eq!(fs::read(tape).unwrap(), before);
    let public = log(&cfg);
    let last = public.lines().last().unwrap();
    assert!(last.contains(r#""reason":"capacity""#));
    assert!(last.contains(r#""trace_omitted":true"#));
    assert!(!last.contains(r#""bid_"#));
    let stop = Interrupt::new();
    stop.cancel();
    assert!(!attempt(&cfg, 1 << 20, Some(&stop)));
    assert_eq!(fs::read(tape).unwrap(), before);
    assert_eq!(log(&cfg), public);
}

#[test]
fn either_sink_can_fail_without_changing_the_typed_row_bag() {
    let files = Files::new();
    let mut cfg = files.config(mode());
    cfg.trace = Some(files.0.clone());
    assert!(attempt(&cfg, 1 << 20, None));
    let public = log(&cfg);
    assert!(public.contains(r#""trace_omitted":true"#));
    assert!(public.contains(r#""fallback":false"#));
    cfg.trace = Some(files.0.join("private"));
    cfg.log = Some(files.0.clone());
    assert!(attempt(&cfg, 1 << 20, None));
    // A private write can be orphaned if the later aggregate append fails.
    assert_eq!(
        fs::read_to_string(cfg.trace.as_ref().unwrap())
            .unwrap()
            .lines()
            .count(),
        1
    );
}

#[test]
fn private_legacy_tape_must_never_share_the_aggregate_destination() {
    for alias in [false, true] {
        if alias && !cfg!(unix) {
            continue;
        }
        let files = Files::new();
        let mut cfg = files.config(mode());
        if alias {
            let path = cfg.log.as_ref().unwrap();
            drop(new_file(path));
            fs::hard_link(path, cfg.trace.as_ref().unwrap()).unwrap();
        } else {
            cfg.trace.clone_from(&cfg.log);
        }
        assert!(attempt(&cfg, 1 << 20, None));
        let public = log(&cfg);
        assert_eq!(public.lines().count(), 1);
        assert!(public.contains(r#""trace_omitted":true"#));
        assert!(!public.contains(r#""events":["#));
    }
}

#[cfg(unix)]
#[test]
fn refuse_world_readable_private_transcript() {
    use std::os::unix::fs::PermissionsExt;
    let files = Files::new();
    let cfg = files.config(mode());
    let path = cfg.trace.as_ref().unwrap();
    fs::write(path, b"previous\n").unwrap();
    fs::set_permissions(path, fs::Permissions::from_mode(0o644)).unwrap();
    assert!(attempt(&cfg, 1 << 20, None));
    assert_eq!(fs::read(path).unwrap(), b"previous\n");
    assert!(log(&cfg).contains(r#""trace_omitted":true"#));
}

#[test]
fn busy_transcript_cannot_be_appended_without_ownership() {
    let files = Files::new();
    let cfg = files.config(mode());
    let path = cfg.trace.as_ref().unwrap();
    let held = new_file(path);
    held.try_lock().unwrap();
    assert!(attempt(&cfg, 1 << 20, None));
    assert_eq!(held.metadata().unwrap().len(), 0);
    assert!(log(&cfg).contains(r#""trace_omitted":true"#));
    // Releasing a claim must not depend on every copy of its handle
    // having closed. Keep this handle live across the second attempt.
    held.unlock().unwrap();
    assert!(attempt(&cfg, 1 << 20, None));
    assert_eq!(fs::read_to_string(path).unwrap().lines().count(), 1);
    let report = log(&cfg);
    assert_eq!(report.lines().count(), 2);
    assert!(
        report
            .lines()
            .last()
            .unwrap()
            .contains(r#""trace_omitted":false"#)
    );
}

#[test]
fn a_full_scratch_reservation_can_decline_only_the_record() {
    use super::{Counts, Meter, Proof, Space};
    let files = Files::new();
    let cfg = files.config(mode());
    let mut meter = Meter::new(&cfg);
    let budget = MemoryBudget::new(1 << 20);
    let mut space = Space::new(Some(&budget), 0, None).unwrap();
    let pair = (TermId(1), TermId(1));
    meter.decide(pair, Proof::Zero(true), &mut space).unwrap();
    let counts = || Counts {
        sources: 1,
        targets: 1,
        pairs: 1,
    };
    let before = budget.used();
    let without_output = space.peak();
    let hold = budget.try_charge(budget.available()).unwrap();
    meter.report(
        (&cfg, mode()),
        None,
        1,
        counts(),
        "eligible",
        Some(&mut space),
    );
    assert!(log(&cfg).contains(r#""trace_omitted":true"#));
    assert!(!cfg.trace.as_ref().unwrap().exists());
    drop(hold);
    assert_eq!(budget.used(), before);
    meter.report(
        (&cfg, mode()),
        None,
        1,
        counts(),
        "eligible",
        Some(&mut space),
    );
    assert!(
        log(&cfg)
            .lines()
            .last()
            .unwrap()
            .contains(r#""trace_omitted":false"#)
    );
    assert_eq!(budget.used(), before);
    assert!(space.peak() > without_output);
}

#[cfg(unix)]
#[test]
fn other_streams_cannot_receive_private_ids() {
    use std::{env, os::unix::fs::symlink, process::Command};
    const CHILD: &str = "TL_TEST_CRJ_AGGREGATE_ALIAS";
    if env::var_os(CHILD).is_some() {
        let files = Files::new();
        let mut cfg = files.config(mode());
        cfg.trace = Some("private".into());
        assert!(attempt(&cfg, 1 << 20, None));
        assert!(log(&cfg).contains(r#""trace_omitted":true"#));
        return;
    }
    let test = std::thread::current().name().unwrap().to_owned();
    for key in [
        "TL_CRJ_DOMAIN_LOG",
        "TL_REPR_LOG",
        "TL_MEMORY_LOG",
        "TL_CRJ_TRACE_FACTORS",
    ] {
        for alias in ["private", "public-link"] {
            let files = Files::new();
            let tape = files.0.join("private");
            drop(new_file(&tape));
            symlink("private", files.0.join("public-link")).unwrap();
            let result = Command::new(env::current_exe().unwrap())
                .current_dir(&files.0)
                .args(["--exact", &test, "--nocapture"])
                .env(CHILD, "1")
                .env(key, alias)
                .output()
                .unwrap();
            assert_eq!(fs::metadata(&tape).unwrap().len(), 0, "{key} via {alias}");
            assert!(
                result.status.success()
                    && String::from_utf8_lossy(&result.stdout).contains("1 passed"),
                "{key} via {alias}: {}",
                String::from_utf8_lossy(&result.stderr)
            );
        }
    }
}
