use super::*;

fn profile(rows: u64, encoding: Encoding, shared: bool) -> Option<PrefixProfile> {
    let blocks = rows.div_ceil(256);
    let (bytes, refs) = if shared {
        (22 * blocks, blocks)
    } else {
        (rows * 2, 0)
    };
    Some(PrefixProfile::new(
        encoding,
        (rows.saturating_sub(255), rows),
        blocks,
        rows,
        bytes,
        refs,
        shared,
        false,
    ))
}

#[test]
fn independent_controls_fail_closed() {
    assert_eq!(Policy::parse("factor"), Some(Policy::Factor));
    assert_eq!(Policy::parse("rows"), Some(Policy::Rows));
    assert_eq!(Sweep::parse("column"), Some(Sweep::Column));
    assert_eq!(Sweep::parse("off"), Some(Sweep::Off));
    assert_eq!(Access::parse("auto"), Some(Access::Auto));
    assert_eq!(Access::parse("cardinality"), Some(Access::Cardinality));
    assert_eq!(Access::parse("calibrated"), Some(Access::Calibrated));
    assert_eq!(Access::parse("adaptive"), Some(Access::Adaptive));
    for s in ["", "1", "enabled", "AUTO", " auto"] {
        assert_eq!(Policy::parse(s), None);
        assert_eq!(Sweep::parse(s), None);
        assert_eq!(Access::parse(s), None);
    }
}

#[test]
fn count_shortcuts_are_never_forced_to_expand_by_auto() {
    let star = |rows| {
        Star::new(100, rows, 4096)
            .arm(10_000, profile(10_000, Encoding::Packed, false))
            .arm(10_000, profile(10_000, Encoding::Adaptive, true))
    };
    assert_eq!(
        star(100).choose(Policy::Auto, None).operator(),
        Operator::Current
    );
    assert_eq!(
        star(1_000_000).choose(Policy::Auto, Some(4096)).operator(),
        Operator::Factor
    );
    let refused = star(u64::MAX).choose(Policy::Factor, Some(4095));
    assert_eq!(
        (refused.operator(), refused.reason()),
        (Operator::Current, Reason::Budget)
    );
    assert_eq!(
        star(1).choose(Policy::Factor, None).operator(),
        Operator::Factor
    );
    assert_eq!(
        star(1).choose(Policy::Rows, Some(0)).operator(),
        Operator::Rows
    );
    assert_eq!(star(1).choose(Policy::Off, None).reason(), Reason::Disabled);
    assert_eq!(
        Star::new(1, 5, 4)
            .arm(5, None)
            .arm(7, None)
            .choose(Policy::Auto, None)
            .reason(),
        Reason::MissingProfile
    );
}

#[test]
fn orientation_prices_shared_access_without_changing_the_demands() {
    let local = profile(4096, Encoding::Packed, false);
    let shared = profile(4096, Encoding::Packed, true);
    let choose = |x, y, p, q| {
        Rectangle::new(x, y, 0)
            .directions(p, q)
            .choose(Sweep::Auto, None)
    };
    assert_eq!(
        choose(4, 3, local, local).operator(),
        Direction::ColumnFirst
    );
    let first = choose(4, 3, local, shared);
    assert_eq!((first.operator(), first.rows()), (Direction::RowFirst, 12));
    let second = choose(3, 4, shared, local);
    assert_eq!(second.operator(), Direction::ColumnFirst);
    assert_eq!(second.scores(), [first.scores()[1], first.scores()[0]]);
    let no_layout = choose(u64::MAX, 2, local, None);
    assert_eq!(
        (no_layout.operator(), no_layout.reason(), no_layout.rows()),
        (Direction::ColumnFirst, Reason::Cardinality, u64::MAX)
    );
    let order = |policy| Rectangle::new(8, 10, 0).choose(policy, None).operator();
    assert_eq!(order(Sweep::Off), Direction::Fallback);
    assert_eq!(order(Sweep::Row), Direction::RowFirst);
    assert_eq!(order(Sweep::Column), Direction::ColumnFirst);
    let budget = Rectangle::new(8, 10, 500).choose(Sweep::Column, Some(499));
    assert_eq!(
        (budget.operator(), budget.reason()),
        (Direction::Fallback, Reason::Budget)
    );
}

#[test]
fn fixed_endpoints_distinguish_cost_from_storage_admission() {
    let pair = |encoding, shared| {
        Intersection::default()
            .arm(Some(512), profile(512, encoding, shared))
            .arm(Some(32_000), profile(32_000, encoding, shared))
    };
    let v5 = pair(Encoding::Packed, false).choose(Access::Auto);
    let v6 = pair(Encoding::Adaptive, false).choose(Access::Auto);
    assert!(v5.scores()[1] < v6.scores()[1]);
    assert_eq!(v5.operator(), Kernel::Packed);
    assert_eq!(v6.operator(), Kernel::Cursor);
    assert_eq!(
        pair(Encoding::Packed, true).choose(Access::Auto).operator(),
        Kernel::Cursor
    );
    assert_eq!(
        pair(Encoding::Packed, false)
            .choose(Access::Cursor)
            .operator(),
        Kernel::Cursor
    );
    assert_eq!(
        pair(Encoding::Adaptive, true)
            .choose(Access::Packed)
            .operator(),
        Kernel::Packed
    );
    let tiny = Intersection::default()
        .arm(Some(17), profile(17, Encoding::Packed, false))
        .arm(Some(1024), profile(1024, Encoding::Packed, false))
        .choose(Access::Auto);
    assert_eq!(tiny.reason(), Reason::Cardinality);
    let unknown = Intersection::default()
        .arm(Some(1024), None)
        .arm(None, None)
        .choose(Access::Auto);
    assert_eq!(
        (unknown.operator(), unknown.reason()),
        (Kernel::Cursor, Reason::MissingProfile)
    );
    let large = (0..9).fold(Intersection::default(), |i, _| i.arm(Some(1), None));
    assert_eq!(large.choose(Access::Auto).reason(), Reason::Unsupported);
}

#[test]
fn observed_cache_state_changes_costs_without_overriding_capabilities() {
    let pair = |mode, cached, lanes, policy| {
        let input = |rows| {
            profile(rows, Encoding::Adaptive, false).map(|p| p.with_tail(mode, cached, lanes))
        };
        Intersection::default()
            .arm(Some(512), input(512))
            .arm(Some(32_000), input(32_000))
            .choose(policy)
    };
    let cold = pair(TailCache::Stream, 0, u64::MAX, Access::Adaptive);
    let hot = pair(TailCache::Stream, u64::MAX, u64::MAX, Access::Adaptive);
    assert_eq!(cold.operator(), Kernel::Packed);
    assert_eq!(hot.operator(), Kernel::Cursor);
    assert!(cold.scores()[0] > hot.scores()[0]);
    assert_eq!(cold.scores()[1], hot.scores()[1]);
    let physical = pair(TailCache::Stream, u64::MAX, u64::MAX, Access::Calibrated);
    assert_eq!(physical.scores(), cold.scores());
    assert_eq!(physical.operator(), Kernel::Packed);
    let cardinality = pair(TailCache::Stream, 0, u64::MAX, Access::Cardinality);
    assert_eq!(cardinality.operator(), Kernel::Cursor);
    assert_eq!(
        cardinality.scores(),
        pair(TailCache::Resident, u64::MAX, 0, Access::Cardinality).scores()
    );
    let decoded = pair(TailCache::Stream, 0, 0, Access::Adaptive);
    assert_eq!(decoded.operator(), Kernel::Cursor);
    assert!(decoded.scores()[1] > cold.scores()[1]);
    let resident = pair(TailCache::Resident, u64::MAX, 0, Access::Adaptive);
    assert_eq!(resident.operator(), Kernel::Packed);
    assert_eq!(resident.reason(), Reason::Residency);
    let off = pair(TailCache::Unavailable, 0, 0, Access::Adaptive);
    assert_eq!(off.reason(), Reason::Unsupported);
    for policy in [Access::Auto, Access::Packed, Access::Cursor] {
        let before = pair(TailCache::Stream, 0, 0, policy);
        let after = pair(TailCache::Resident, u64::MAX, u64::MAX, policy);
        assert_eq!(before.scores(), after.scores());
        assert_eq!(before.operator(), after.operator());
    }
    let one = profile(5000, Encoding::Packed, false)
        .map(|p| p.with_tail(TailCache::Resident, 0, p.blocks()));
    assert_eq!(
        Intersection::default()
            .arm(None, one)
            .choose(Access::Adaptive)
            .operator(),
        Kernel::Packed
    );
    assert_eq!(
        Intersection::default()
            .arm(None, one)
            .choose(Access::Auto)
            .operator(),
        Kernel::Cursor
    );
}

#[test]
fn extreme_inputs_saturate_without_affecting_storage_answers() {
    let extreme = Some(PrefixProfile::new(
        Encoding::Adaptive,
        (u64::MAX, u64::MAX),
        u64::MAX,
        u64::MAX,
        u64::MAX,
        u64::MAX,
        true,
        true,
    ));
    let plan = (0..8).fold(Intersection::default(), |i, _| i.arm(None, extreme));
    let decision = plan.choose(Access::Auto);
    assert_eq!(decision.rows(), u64::MAX);
    assert!(
        decision
            .scores()
            .iter()
            .all(|&cost| cost > u128::from(u64::MAX))
    );
    let mut record = Vec::new();
    decision.write(&mut record, Outcome::Declined).unwrap();
    let record = String::from_utf8(record).unwrap();
    for field in [
        r#""schema":"repr-1""#,
        r#""shape":"intersection""#,
        r#""outcome":"Declined""#,
        r#""exact_inputs":false"#,
        r#""budget":null"#,
        r#""sampled":8"#,
    ] {
        assert!(record.contains(field), "{record}");
    }
    assert_eq!(record.lines().count(), 1);
}
