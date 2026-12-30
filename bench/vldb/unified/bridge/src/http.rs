//! Provide the real server only its read-only snapshot entry point. A
//! benchmark process serves one immutable verified relation until it exits.
use crate::Bridge;
use std::{
    ffi::OsStr,
    io,
    sync::OnceLock,
    time::{Duration, Instant},
};
use triplelight::exec::Entailment;

static VIEW: OnceLock<Bridge> = OnceLock::new();

pub(crate) fn entailment_arg(_: &[String]) -> Entailment {
    Entailment::Simple
}

// The bridge serves only the verified relation installed by serve().
// It never opens a second snapshot through the production CLI.
fn serve_read_only(args: &[String]) {
    let view = VIEW.get().expect("snapshot installed before server startup");
    server::serve_snapshot(view, args);
}

#[path = "../../../../../src/bin/server.rs"]
mod server;

fn check(host: Option<&OsStr>, port: u16, timeout: Duration, memory_mib: u64) -> io::Result<()> {
    if host.is_some_and(|value| value != "127.0.0.1") {
        return Err(io::Error::new(
            io::ErrorKind::PermissionDenied,
            "only the IPv4 loopback address is permitted",
        ));
    }
    if port == 0
        || timeout.is_zero()
        || Instant::now().checked_add(timeout).is_none()
        || memory_mib == 0
        || memory_mib.checked_mul(1 << 20).is_none()
    {
        return Err(io::ErrorKind::InvalidInput.into());
    }
    Ok(())
}

/// Launch the native immutable HTTP query worker in this process. Supply a
/// dedicated TRIPLELIGHT_SCRATCH_DIR for its budgeted spill sweeper. A bind
/// or worker failure is fatal, as for the ordinary native server.
pub fn serve(snapshot: Bridge, port: u16, timeout: Duration, memory_mib: u64) -> io::Result<()> {
    if std::env::var_os("TL_SEGMENT_STORE").is_some() {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "the bridge serves only its verified relation",
        ));
    }
    check(
        std::env::var_os("TRIPLELIGHT_HOST").as_deref(),
        port,
        timeout,
        memory_mib,
    )?;
    VIEW.set(snapshot)
        .map_err(|_| io::ErrorKind::AlreadyExists)?;
    let args = [
        "bridge".to_string(),
        "serve".to_string(),
        "verified-relation".to_string(),
        port.to_string(),
        "--no-stats".to_string(),
        format!("--query-timeout={}", timeout.as_secs_f64()),
        format!("--query-memory-mb={memory_mib}"),
    ];
    server::run("serve", &args);
    Ok(())
}

#[cfg(test)]
#[test]
fn reject_public_endpoints_and_overflowing_budgets() {
    let duration = Duration::from_secs(1);
    assert!(check(None, 8281, duration, 16).is_ok());
    assert!(check(Some(OsStr::new("127.0.0.1")), 8281, duration, 16).is_ok());
    for host in [
        "0.0.0.0",
        "::",
        "localhost",
        "10.0.0.1",
        "::1",
        "127.0.0.1:80",
        "",
    ] {
        assert_eq!(
            check(Some(OsStr::new(host)), 8281, duration, 16)
                .unwrap_err()
                .kind(),
            io::ErrorKind::PermissionDenied
        );
    }
    for (port, timeout, budget) in [
        (0, duration, 16),
        (8281, Duration::ZERO, 16),
        (8281, Duration::MAX, 16),
        (8281, duration, 0),
        (8281, duration, u64::MAX),
    ] {
        assert_eq!(
            check(None, port, timeout, budget).unwrap_err().kind(),
            io::ErrorKind::InvalidInput
        );
    }
}
