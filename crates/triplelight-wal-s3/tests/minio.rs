//! Run explicitly against an isolated MinIO bucket in the named untimed machine slot.
//! Required env: TRIPLELIGHT_MINIO_ENDPOINT, BUCKET, ACCESS_KEY_ID, SECRET_ACCESS_KEY.

use opendal::services;
use triplelight_storage::store::WalBackend;
use triplelight_storage::store::wal_conformance::wal_backend_conformance;
use triplelight_wal_s3::S3Wal;

fn config() -> (String, String, String, String) {
    let get = |suffix: &str| {
        std::env::var(format!("TRIPLELIGHT_MINIO_{suffix}"))
            .unwrap_or_else(|_| panic!("missing TRIPLELIGHT_MINIO_{suffix}"))
    };
    (
        get("ENDPOINT"),
        get("BUCKET"),
        get("ACCESS_KEY_ID"),
        get("SECRET_ACCESS_KEY"),
    )
}

fn builder(config: &(String, String, String, String)) -> services::S3 {
    services::S3::default()
        .endpoint(&config.0)
        .bucket(&config.1)
        .region("us-east-1")
        .access_key_id(&config.2)
        .secret_access_key(&config.3)
}

fn prefix(label: &str) -> String {
    let mut random = [0u8; 16];
    getrandom::fill(&mut random).expect("test prefix entropy");
    format!(
        "{label}-{}",
        random
            .iter()
            .map(|b| format!("{b:02x}"))
            .collect::<String>()
    )
}

#[test]
#[ignore = "requires an isolated MinIO bucket and a named untimed machine slot"]
fn minio_wal_backend_conformance() {
    let (endpoint, bucket, access, secret) = config();
    let config = (endpoint, bucket, access, secret);
    let prefix = prefix("conformance");
    wal_backend_conformance(|| {
        Box::new(S3Wal::new(builder(&config), &prefix).expect("build S3 WAL"))
    });
}

#[test]
#[ignore = "requires an isolated MinIO bucket and a named untimed machine slot"]
fn minio_store_commit_reopen_and_compact() {
    use triplelight_core::model::{DatasetChange, GraphTarget, Perm};
    use triplelight_core::storage::{DatasetView, Snapshot};
    use triplelight_rdf::{Literal, NamedNode, Triple};
    use triplelight_storage::store::{Change, NTriplesBase, Store, StoreOptions};

    let config = config();
    let prefix = prefix("store");
    let dir = std::env::temp_dir().join(format!("rdf-s3-minio-{}-{prefix}", std::process::id()));
    let open = || {
        let wal = S3Wal::new(builder(&config), &prefix).unwrap();
        Store::open_with_options(
            &dir,
            None,
            Box::new(NTriplesBase { workers: 1 }),
            StoreOptions { wal: Box::new(wal) },
        )
        .unwrap()
    };
    let iri = |name: &str| NamedNode::new(format!("urn:s3:{name}")).unwrap();
    let triple = Triple::new(
        iri("subject"),
        iri("predicate"),
        Literal::new_simple_literal("value"),
    );

    let store = open();
    store
        .commit_dataset(&[
            DatasetChange::Quad(GraphTarget::Default, Change::Insert, triple.clone()),
            DatasetChange::Quad(GraphTarget::Named(iri("graph")), Change::Insert, triple),
        ])
        .unwrap();
    drop(store);
    let store = open();
    assert_eq!(store.snapshot().count(Perm::Spo, &[]).unwrap(), 1);
    assert_eq!(store.snapshot().graph_names().unwrap().len(), 1);
    store.compact().unwrap();
    drop(store);
    let store = open();
    assert_eq!(store.snapshot().count(Perm::Spo, &[]).unwrap(), 1);
    assert_eq!(store.snapshot().graph_names().unwrap().len(), 1);
    drop(store);
    std::fs::remove_dir_all(dir).unwrap();
}

/// Run this test twice with the same prefix, restarting MinIO between the
/// `write` and `replay` stages. It checks replay after the object server exits.
#[test]
#[ignore = "requires MinIO and an external server restart between two stages"]
fn minio_replay_across_server_restart() {
    use std::path::Path;

    let config = config();
    let prefix = std::env::var("TRIPLELIGHT_MINIO_RESTART_PREFIX").expect("restart prefix");
    let stage = std::env::var("TRIPLELIGHT_MINIO_RESTART_STAGE").expect("restart stage");
    let mut wal = S3Wal::new(builder(&config), &prefix).unwrap();
    wal.open(Path::new("/unused-local-store-lock")).unwrap();
    match stage.as_str() {
        "write" => {
            assert_eq!(wal.replay().unwrap(), b"");
            wal.append(b"persisted-after-server-restart").unwrap();
            wal.sync().unwrap();
        }
        "replay" => assert_eq!(wal.replay().unwrap(), b"persisted-after-server-restart"),
        _ => panic!("restart stage must be write or replay"),
    }
}

#[cfg(feature = "wal-fault-injection")]
#[test]
#[ignore = "requires an isolated MinIO bucket and a named untimed machine slot"]
fn minio_segment_and_head_crash_boundaries() {
    use std::path::Path;
    use triplelight_wal_s3::FailurePoint;

    let config = config();
    let prefix = prefix("faults");
    let reopen = || {
        let mut wal = S3Wal::new(builder(&config), &prefix).unwrap();
        wal.open(Path::new("/unused-local-store-lock")).unwrap();
        wal
    };
    let mut wal = reopen();
    wal.append(b"old").unwrap();
    wal.sync().unwrap();
    drop(wal);

    for point in [
        FailurePoint::BeforeSegment,
        FailurePoint::AfterSegment,
        FailurePoint::BeforeHead,
        FailurePoint::AfterHead,
    ] {
        let mut wal = reopen();
        wal.append(b"new").unwrap();
        wal.fail_once(point);
        assert!(wal.sync().is_err());
        drop(wal);
        let mut wal = reopen();
        let got = wal.replay().unwrap();
        assert!(
            got == b"old" || got == b"oldnew",
            "mixed WAL bytes: {got:?}"
        );
        wal.reset_with(b"old").unwrap();
    }

    for point in [FailurePoint::BeforeHead, FailurePoint::AfterHead] {
        let mut wal = reopen();
        wal.fail_once(point);
        assert!(wal.reset_with(b"replacement").is_err());
        drop(wal);
        let mut wal = reopen();
        let got = wal.replay().unwrap();
        assert!(
            got == b"old" || got == b"replacement",
            "mixed reset: {got:?}"
        );
        wal.reset_with(b"old").unwrap();

        let mut wal = reopen();
        wal.fail_once(point);
        assert!(wal.truncate(1).is_err());
        drop(wal);
        let mut wal = reopen();
        let got = wal.replay().unwrap();
        assert!(got == b"old" || got == b"o", "mixed truncate: {got:?}");
        wal.reset_with(b"old").unwrap();

        let mut wal = reopen();
        wal.fail_once(point);
        assert!(wal.reset().is_err());
        drop(wal);
        let mut wal = reopen();
        let got = wal.replay().unwrap();
        assert!(
            got == b"old" || got.is_empty(),
            "mixed reset-empty: {got:?}"
        );
        wal.reset_with(b"old").unwrap();
    }
}
