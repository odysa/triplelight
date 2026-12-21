use super::*;

#[test]
fn ledger_records_early_refusal_cancellation_and_live_runs() {
    const CHILD: &str = "TL_TEST_SERIAL_LEDGER";
    if std::env::var_os(CHILD).is_none() {
        let path = concat!(
            module_path!(),
            "::ledger_records_early_refusal_cancellation_and_live_runs"
        );
        let name = path.split_once("::").unwrap().1;
        let child = std::process::Command::new(std::env::current_exe().unwrap())
            .args(["--exact", name, "--nocapture"])
            .env(CHILD, "1")
            .env("TL_PACKED_LEDGER", "serial")
            .env("TL_PACKED_SCRATCH", "roles")
            .env("TL_PACKED_FILTER", "fence")
            .env("TL_PACKED_BORROW", "0")
            .output()
            .unwrap();
        let log = String::from_utf8(child.stderr).unwrap();
        assert!(child.status.success(), "{log}");
        let rows: Vec<_> = log
            .lines()
            .filter(|s| s.starts_with("packed_ledger "))
            .collect();
        let states = rows
            .iter()
            .map(|s| s.split_whitespace().nth(1).unwrap())
            .collect::<Vec<_>>();
        assert_eq!(
            states,
            [
                "state=capacity",
                "state=begin",
                "state=refuse",
                "state=decline",
                "state=capacity",
                "state=begin",
                "state=acquire",
                "state=emit",
                "state=release",
                "state=unwind",
                "state=capacity",
                "state=begin",
                "state=acquire",
                "state=emit",
                "state=release",
                "state=complete"
            ],
            "{log}"
        );
        assert!(rows[7].contains("repeat=5 ") && rows[13].contains("repeat=257 "));
        assert!(rows[9].ends_with("total=0") && rows[15].ends_with("total=0"));
        return;
    }
    let data = rows(1, (0..257).map(|i| 1 + 31 * i))
        .chain(rows(2, 1..=8192))
        .collect::<Vec<_>>();
    let indexes = [Some(index(&data, Some(V5), Mode::Stream, 589_184).0)];
    let a = indexes[0].as_ref().unwrap();
    let pool = a.packed.as_ref().unwrap();
    let run = |send: &mut dyn FnMut(TermId)| intersect_tails(&indexes, pair(a), &|| {}, Some(send));
    let held = pool
        .reserve(pool.limit, Reservation::Scratch)
        .unwrap()
        .unwrap();
    assert_eq!(run(&mut |_| panic!()).unwrap(), None);
    drop(held);
    let mut seen = 0;
    let err = catch_unwind(AssertUnwindSafe(|| {
        let _ = run(&mut |_| {
            seen += 1;
            assert!(seen < 5);
        });
    }));
    assert!(err.is_err());
    assert_eq!(seen, 5);
    assert_eq!(run(&mut |_| {}).unwrap(), Some(257));
}
