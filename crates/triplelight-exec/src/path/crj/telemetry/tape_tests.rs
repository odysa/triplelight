use super::{Config, Counts, Meter, Mode, Proof, Space, TermId, Walk};
use crate::MemoryBudget;
use std::{fs, path::PathBuf, sync::atomic::{AtomicU64, Ordering}};

pub(super) struct Files(pub(super) PathBuf);

impl Files {
    pub(super) fn new() -> Self {
        static NEXT: AtomicU64 = AtomicU64::new(0);
        let serial = NEXT.fetch_add(1, Ordering::Relaxed);
        let root = std::env::temp_dir().join(format!("tl-prefix-{}-{serial}", std::process::id()));
        fs::create_dir(&root).unwrap();
        Self(root)
    }

    pub(super) fn config(&self, mode: Mode) -> Config {
        Config {
            log: Some(self.0.join("dispatch")),
            trace: Some(self.0.join("trace")),
            ..Config::new(mode)
        }
    }
}

impl Drop for Files {
    fn drop(&mut self) { let _ = fs::remove_dir_all(&self.0); }
}

#[test]
fn only_explicit_private_paired_and_meeting_get_the_larger_limits() {
    let pair = (TermId(1), TermId(2));
    for mode in [Mode::Paired, Mode::Meeting, Mode::Forward, Mode::Auto] {
        let budget = MemoryBudget::new(128 << 20);
        {
            let mut meter = Meter::new(&Config::new(mode));
            let mut space = Space::new(Some(&budget), 0, None).unwrap();
            meter.round(&space);
            meter.event(pair, false, 1, Some(pair.1), false, &mut space).unwrap();
            meter.decide(pair, Proof::Forward, &mut space).unwrap();
            assert_eq!(budget.used(), 0);
        }

        let wide = cfg!(feature = "crj-expanded-trace") && matches!(mode, Mode::Paired | Mode::Meeting);
        let (events, pairs) = if wide { (1_048_576, 524_288) } else { (65_536, 4_096) };
        // Reach one real boundary per run. The other buffer stays small
        // but charged, and no large transcript is ever serialized.
        for (limit, deliveries, decisions) in [("event_limit", events, 1), ("pair_limit", 1, pairs)] {
            let files = Files::new();
            let cfg = files.config(mode);
            let mut meter = Meter::new(&cfg);
            let other = 73;
            let mut space = Space::new(Some(&budget), other, None).unwrap();
            for k in 1..=deliveries {
                meter.round(&space);
                meter.event(pair, false, k, None, true, &mut space).unwrap();
            }
            let with_events = budget.used();
            assert!(with_events > other);
            for i in 0..decisions {
                let demand = (TermId(i as u64 + 1), pair.1);
                meter.decide(demand, Proof::Exhaust, &mut space).unwrap();
            }
            assert!(budget.used() > with_events);

            let charged = budget.used() - other;
            let peak = space.peak();
            let hold = budget.try_charge(budget.available()).unwrap();
            assert!(space.input(1).is_none());
            if limit == "event_limit" {
                meter.round(&space);
                meter.event(pair, false, deliveries + 1, None, true, &mut space).unwrap();
            } else {
                meter.decide(pair, Proof::Exhaust, &mut space).unwrap();
            }
            assert_eq!(budget.available(), charged);
            assert_eq!(space.peak(), peak);

            // Reuse the whole refund before a second omission. Even a
            // schedule change must preserve the first reason and charge.
            space.input(charged).unwrap();
            meter.assistance(true, &mut space);
            assert_eq!(budget.available(), 0);
            assert_eq!(space.peak(), peak);
            let counts = Counts { sources: decisions, targets: 1, pairs: decisions };
            meter.report((&cfg, mode), None, decisions, counts, "eligible", Some(&mut space));
            let log = fs::read_to_string(files.0.join("dispatch")).unwrap();
            assert!(log.contains(r#""trace_omitted":true"#));
            if wide {
                assert!(log.contains(r#""trace_profile":"expanded-v1""#));
                assert!(log.contains(&format!(r#""trace_status":"{limit}""#)));
            } else {
                assert!(!log.contains(r#""trace_profile":"#));
                assert!(!log.contains(r#""trace_status":"#));
            }
            assert!(!files.0.join("trace").exists());
            drop(hold);
            drop(space);
            assert_eq!(budget.used(), 0);
        }
    }
}

#[test]
fn paid_and_zero_decisions_preserve_exact_v1_bytes() {
    let files = Files::new();
    let cfg = files.config(Mode::Meeting);
    let mut meter = Meter::new(&cfg);
    let budget = MemoryBudget::new(1 << 20);
    {
        let mut space = Space::new(Some(&budget), 0, None).unwrap();
        let pair = (TermId(101), TermId(102));
        meter.round(&space);
        meter.event(pair, false, 1, Some(pair.1), false, &mut space).unwrap();
        meter.event(pair, true, 1, Some(pair.0), false, &mut space).unwrap();
        meter.decide(pair, Proof::Forward, &mut space).unwrap();
        meter.decide((TermId(103), TermId(103)), Proof::Zero(true), &mut space).unwrap();
        let saved = budget.used();
        let walk = Walk { predicate: Some(TermId(55)), reverse: false, zero: true, once: false };
        let counts = Counts { sources: 2, targets: 2, pairs: 2 };
        meter.report((&cfg, cfg.mode), Some(&walk), 3, counts, "eligible", Some(&mut space));
        assert_eq!(budget.used(), saved);
        #[cfg(feature = "crj-expanded-trace")]
        assert!(space.peak() >= saved + 8192);
    }
    assert_eq!(budget.used(), 0);
    let tape = fs::read_to_string(files.0.join("trace")).unwrap();
    assert_eq!(tape, concat!(
        r#"{"v":1,"strategy":"meeting","plus":false,"inverse":false,"predicate_known":true,"pairs":[[101,102],[103,103]],"#,
        r#""zero":[[103,103,true]],"events":[[1,101,102,"f",101,1,102,false],[1,101,102,"r",102,1,101,false]],"#,
        r#""decisions":[[0,103,103,"zero",true],[1,101,102,"forward",true]]}"#, "\n",
    ));
    let log = fs::read_to_string(files.0.join("dispatch")).unwrap();
    assert!(log.contains(r#""trace_omitted":false"#));
    assert!(!log.contains("[101,102]"));
    assert_eq!(log.contains(r#""trace_profile":"expanded-v1","trace_status":"complete""#),
               cfg!(feature = "crj-expanded-trace"));
}

#[cfg(feature = "crj-expanded-trace")]
#[test]
fn declined_incomplete_unfunded_and_failed_records_publish_no_tape() {
    let files = Files::new();
    let mut cfg = files.config(Mode::Paired);
    let pair = (TermId(1), TermId(1));
    for state in ["declined", "incomplete", "omitted", "write_error"] {
        let budget = MemoryBudget::new(if state == "omitted" { 1024 } else { 1 << 20 });
        let mut space = Space::new(Some(&budget), 0, None).unwrap();
        let mut meter = Meter::new(&cfg);
        meter.decide(pair, Proof::Zero(true), &mut space).unwrap();
        let count = if state == "incomplete" { 2 } else { 1 };
        let reason = if state == "declined" { "capacity" } else { "eligible" };
        if state == "write_error" { cfg.trace = Some(files.0.clone()) }
        meter.report((&cfg, cfg.mode), None, 2, Counts { sources: 1, targets: 1, pairs: count },
                     reason, Some(&mut space));
        let log = fs::read_to_string(files.0.join("dispatch")).unwrap();
        let line = log.lines().last().unwrap();
        assert!(line.contains(&format!(r#""trace_status":"{state}""#)));
        assert!(line.contains(r#""trace_omitted":true"#));
        assert!(!files.0.join("trace").exists());
    }
}

#[test]
fn refused_private_traces_leave_no_ledger_or_file() {
    use super::super::protocol::Plateau;
    for mode in [Mode::Concave { meeting: false }, Mode::Plateau { meeting: true, cutoff: Plateau::Two }] {
        for reason in ["capacity", "clock_invariant"] {
            let files = Files::new();
            let cfg = files.config(mode);
            let mut meter = Meter::new(&cfg);
            let mut space = Space::new(None, 0, None).unwrap();
            meter.round(&space);
            meter.event((TermId(1), TermId(2)), false, 1, None, true, &mut space).unwrap();
            meter.report((&cfg, mode), None, 1, Counts { sources: 1, targets: 1, pairs: 1 },
                reason, Some(&mut space));
            let log = fs::read_to_string(files.0.join("dispatch")).unwrap();
            assert!(log.contains(r#""fallback":true"#));
            assert!(log.contains(r#""trace_omitted":true"#));
            assert!(!log.contains(r#""bid_"#));
            assert!(!files.0.join("trace").exists());
        }
    }
}

#[test]
fn completed_counters_distinguish_free_ties_from_lifetime_service() {
    // Synthetic ledger bounds. Four distinct reads and two reuses,
    // with at most two deliveries in the one free round.
    let check = |counts| {
        let mut meter = Meter { events: 6, reused: 2, rounds: 3, ..Meter::default() };
        meter.close_saturated([3, 1, 6, 0], [6, 7, 2], counts)
    };
    assert!(check([4, 4, 6, 2, 1]).is_some());
    assert!(check([4, 4, 6, 0, 1]).is_some());
    for inconsistent in [
        [0, 0, 1, 0, 0], [5, 3, 5, 0, 0], [4, 4, 6, 3, 0],
        [2, 2, 3, 0, 2], [2, 1, 4, 0, 0], [3, 4, 4, 0, 0],
    ] {
        assert!(check(inconsistent).is_none(), "{inconsistent:?}");
    }
}

#[test]
fn an_unwritable_private_trace_is_marked_omitted() {
    use super::super::protocol::Plateau;
    let files = Files::new();
    let mode = Mode::Plateau {
        meeting: false,
        cutoff: Plateau::Two,
    };
    let mut cfg = files.config(mode);
    let tape = files.0.join("trace");
    fs::create_dir(&tape).unwrap();
    let mut space = Space::new(None, 0, None).unwrap();
    let meter = Meter::new(&cfg);
    meter.report((&cfg, mode), None, 0, Counts::default(), "eligible", Some(&mut space));
    let log = fs::read_to_string(files.0.join("dispatch")).unwrap();
    assert!(log.contains(r#""fallback":false"#));
    assert!(log.contains(r#""trace_omitted":true"#));
    fs::remove_dir(&tape).unwrap();
    cfg.log = None;
    meter.report((&cfg, mode), None, 0, Counts::default(), "eligible", Some(&mut space));
    assert_eq!(fs::read_to_string(&tape).unwrap().lines().count(), 1);
}
