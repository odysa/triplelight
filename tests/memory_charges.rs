//! Executor memory charges (#235 allocation audit): structures the executor builds are held against the query budget
//! for as long as they are live, the tracked total never passes the limit, and every charge returns when its owner
//! drops.
use triplelight::embedded::Database;
use triplelight::exec::{Entailment, MemoryBudget, QueryLimits};

/// `groups` subjects, each with one plain-string object of its own and one IRI under a second predicate: grouping on the
/// object gives literal keys, grouping on the subject IRI keys, the same number of groups either way. The queries join
/// both predicates because a grouped single-pattern COUNT is answered from index counts (`count-single`) and never
/// reaches the fold.
fn db_with_literal_keys(groups: u32) -> Database {
    let db = Database::in_memory();
    let mut update = String::from("INSERT DATA {\n");
    for i in 0..groups {
        update.push_str(&format!("<http://ex/s{i}> <http://ex/p> \"k{i:06}\" .\n"));
        update.push_str(&format!("<http://ex/s{i}> <http://ex/q> <http://ex/t{i}> .\n"));
    }
    update.push('}');
    db.update(&update).unwrap();
    db
}

fn peak_of(db: &Database, query: &str) -> u64 {
    let budget = MemoryBudget::new(1 << 30);
    db.query_with_limits(query, Entailment::Simple, QueryLimits { interrupt: None, memory: Some(&budget) }).unwrap();
    assert_eq!(budget.used(), 0, "every charge returns when the query ends: {query}");
    assert!(budget.peak() <= budget.limit());
    budget.peak()
}

/// (c) A COUNT fold under ORDER BY on literal keys is redone keeping row order. The first run's group table is charged
/// until it is released, and it is released before the second run starts: the redone query peaks no higher than the
/// same fold on IRI keys, which runs once (it would be about twice as high if the first table were still held).
#[test]
fn a_redone_count_fold_releases_its_first_group_table_before_the_retry() {
    let groups = 3 * 4096 + 5;
    let db = db_with_literal_keys(groups);
    let redone = "SELECT ?o (COUNT(*) AS ?n) WHERE { ?s <http://ex/p> ?o . ?s <http://ex/q> ?t } GROUP BY ?o ORDER BY ?o";
    let once = "SELECT ?s (COUNT(*) AS ?n) WHERE { ?s <http://ex/p> ?o . ?s <http://ex/q> ?t } GROUP BY ?s ORDER BY ?s";
    let plan = |report: &str| report.lines().find(|l| l.contains("plan_trace")).unwrap_or_default().trim().to_owned();
    let report = db.explain(redone, Entailment::Simple).unwrap();
    assert!(report.contains("strategy=fold-count") && report.contains("order=redone-kept"), "{report}");
    eprintln!("explain redone: {}", plan(&report));
    let report = db.explain(once, Entailment::Simple).unwrap();
    assert!(report.contains("strategy=fold-count") && report.contains("order=free"), "{report}");
    eprintln!("explain once: {}", plan(&report));
    // The group table is charged at 104 bytes per group, every 4096 groups.
    let table = 3 * 4096 * 104;
    let (peak_redone, peak_once) = (peak_of(&db, redone), peak_of(&db, once));
    assert!(peak_once >= table, "the fold's group table is charged: {peak_once}");
    assert!(peak_redone < peak_once + table / 2, "first table released before the retry: {peak_redone} vs {peak_once}");
}
