use std::process::Command;
#[test]
fn disk_snapshot_cli_survives_process_restart() {
    let root=std::env::temp_dir().join(format!("triplelight-disk-cli-{}",std::process::id()));
    std::fs::create_dir(&root).unwrap();
    let nt=root.join("input.nt");let snapshot=root.join("snapshot");
    std::fs::write(&nt,"<urn:s> <urn:p> \"hello\" .\n<urn:s2> <urn:p> \"hello\"@en .\n").unwrap();
    let exe=env!("CARGO_BIN_EXE_triplelight");
    let built=Command::new(exe).arg("build-disk").arg(&nt).arg(&snapshot).arg("--parallel-load=1").output().unwrap();
    assert!(built.status.success(),"{}",String::from_utf8_lossy(&built.stderr));
    let persisted = triplelight::storage::DiskSnapshot::open(&snapshot).unwrap().persisted_stats().unwrap();
    let decoded = triplelight::opt::stats::Stats::decode(persisted.payload(), 2).unwrap();
    assert_eq!(decoded.triple_count, 2);
    let verify=Command::new(exe).arg("verify").arg(&snapshot).output().unwrap();
    assert!(verify.status.success(),"{}",String::from_utf8_lossy(&verify.stderr));
    let query="SELECT ?s ?o WHERE { ?s <urn:p> ?o } ORDER BY ?s";
    let memory=Command::new(exe).arg("query").arg(&nt).arg(query).arg("--parallel-load=1").output().unwrap();
    for _ in 0..2 {
        let disk=Command::new(exe).arg("query").arg(&snapshot).arg(query).arg("--disk").output().unwrap();
        assert!(disk.status.success(),"{}",String::from_utf8_lossy(&disk.stderr));
        assert_eq!(disk.stdout,memory.stdout);
    }
    let explain = Command::new(exe).arg("explain").arg(&snapshot).arg(query).arg("--disk").output().unwrap();
    assert!(explain.status.success(), "{}", String::from_utf8_lossy(&explain.stderr));
    let report = String::from_utf8(explain.stdout).unwrap();
    assert!(report.contains("patterns=1 in=1 out=2 "), "{report}");
    let second=Command::new(exe).arg("build-disk").arg(&nt).arg(&snapshot).arg("--parallel-load=1").output().unwrap();
    assert!(!second.status.success());
    std::fs::remove_dir_all(root).unwrap();
}

/// Kills and reaps a spawned server when dropped, so a failing assertion leaves no process behind.
#[cfg(feature = "server")]
struct ChildGuard(std::process::Child);
#[cfg(feature = "server")]
impl Drop for ChildGuard {
    fn drop(&mut self) { let _ = self.0.kill(); let _ = self.0.wait(); }
}

/// Starts `serve <snapshot> <port> --disk` and returns the raw HTTP response to one SPARQL query.
#[cfg(feature = "server")]
fn serve_disk_and_query(snapshot: &std::path::Path, q: &str) -> String {
    use std::io::{Read, Write};
    use std::net::{TcpListener, TcpStream};
    use std::time::{Duration, Instant};
    let listener=TcpListener::bind("127.0.0.1:0").unwrap(); let port=listener.local_addr().unwrap().port(); drop(listener);
    let child=Command::new(env!("CARGO_BIN_EXE_triplelight")).arg("serve").arg(snapshot).arg(port.to_string()).arg("--disk").stdout(std::process::Stdio::null()).stderr(std::process::Stdio::null()).spawn().unwrap();
    let mut child=ChildGuard(child); let deadline=Instant::now()+Duration::from_secs(10);
    // Retry the whole request until the deadline: right after start-up a connection can be accepted and then
    // reset (seen once on a Linux CI runner during the second restart). A server that never answers still fails.
    loop {
        // Every socket operation gets only the time left before the deadline, so neither a slow accept nor a
        // trickling peer can extend the test past it.
        let left=|| deadline.checked_duration_since(Instant::now()).filter(|d| !d.is_zero())
            .ok_or_else(|| std::io::Error::new(std::io::ErrorKind::TimedOut,"deadline passed"));
        let attempt=(|| -> std::io::Result<String> {
            let addr=std::net::SocketAddr::from(([127,0,0,1],port));
            let mut stream=TcpStream::connect_timeout(&addr,left()?)?;
            let request=format!("POST /sparql HTTP/1.0\r\nHost: localhost\r\nContent-Type: application/sparql-query\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",q.len(),q);
            let mut sent=0;
            while sent<request.len() {
                stream.set_write_timeout(Some(left()?))?;
                match stream.write(&request.as_bytes()[sent..])? {
                    0 => return Err(std::io::Error::new(std::io::ErrorKind::WriteZero,"server closed the connection")),
                    n => sent+=n,
                }
            }
            let mut body=Vec::new(); let mut buf=[0u8;4096];
            loop {
                stream.set_read_timeout(Some(left()?))?;
                match stream.read(&mut buf)? { 0 => break, n => body.extend_from_slice(&buf[..n]) }
            }
            Ok(String::from_utf8_lossy(&body).into_owned())
        })();
        match attempt {
            Ok(r) if !r.is_empty() => return r,
            _ if Instant::now()<deadline => std::thread::sleep(Duration::from_millis(20)),
            other => panic!("server did not answer: {other:?}, status {:?}",child.0.try_wait()),
        }
    }
}

#[cfg(feature = "server")]
#[test]
fn disk_server_restarts_and_answers_without_original_input() {
    let root=std::env::temp_dir().join(format!("triplelight-disk-server-{}",std::process::id()));
    std::fs::create_dir(&root).unwrap();
    let nt=root.join("input.nt");let snapshot=root.join("snapshot");
    std::fs::write(&nt,"<urn:s> <urn:p> \"persisted\" .\n").unwrap();
    let exe=env!("CARGO_BIN_EXE_triplelight");
    let out=Command::new(exe).arg("build-disk").arg(&nt).arg(&snapshot).arg("--parallel-load=1").output().unwrap();
    assert!(out.status.success(),"{}",String::from_utf8_lossy(&out.stderr));
    std::fs::remove_file(nt).unwrap();
    for _ in 0..2 {
        let response=serve_disk_and_query(&snapshot,"SELECT ?o WHERE { <urn:s> <urn:p> ?o }");
        assert!(response.starts_with("HTTP/1.1 200") || response.starts_with("HTTP/1.0 200"),"{response}");
        assert!(response.contains("persisted"),"{response}");
    }
    std::fs::remove_dir_all(root).unwrap();
}

/// `serve --disk` answers through the CLI's snapshot wrapper, which must pass on the store's RDF 1.2 flag: a stored
/// triple term in the results makes the head announce `"version":"1.2"` (#210).
#[cfg(all(feature = "server", feature = "rdf-12"))]
#[test]
fn disk_server_announces_rdf12_results_for_a_stored_triple_term() {
    let root=std::env::temp_dir().join(format!("triplelight-disk-server-rdf12-{}",std::process::id()));
    let _ = std::fs::remove_dir_all(&root);
    std::fs::create_dir(&root).unwrap();
    let nt=root.join("input.nt");let snapshot=root.join("snapshot");
    std::fs::write(&nt,"<urn:s> <urn:p> <<( <urn:a> <urn:b> <urn:c> )>> .\n").unwrap();
    let out=Command::new(env!("CARGO_BIN_EXE_triplelight")).arg("build-disk").arg(&nt).arg(&snapshot).arg("--parallel-load=1").output().unwrap();
    assert!(out.status.success(),"{}",String::from_utf8_lossy(&out.stderr));
    let response=serve_disk_and_query(&snapshot,"SELECT ?o WHERE { <urn:s> <urn:p> ?o }");
    assert!(response.starts_with("HTTP/1.1 200") || response.starts_with("HTTP/1.0 200"),"{response}");
    assert!(response.contains("\"version\":\"1.2\""),"{response}");
    assert!(response.contains("urn:c"),"{response}");
    std::fs::remove_dir_all(root).unwrap();
}

#[cfg(not(feature = "server"))]
#[test]
fn serve_without_the_server_feature_explains_how_to_enable_it() {
    let out=Command::new(env!("CARGO_BIN_EXE_triplelight")).arg("serve").arg("x.nt").output().unwrap();
    assert!(!out.status.success());
    assert!(String::from_utf8_lossy(&out.stderr).contains("--features server"));
}

#[test]
fn build_strategy_can_be_forced_and_matches_fast_path() {
    let root=std::env::temp_dir().join(format!("triplelight-build-strategy-{}",std::process::id()));
    std::fs::create_dir(&root).unwrap();let nt=root.join("data.nt");
    std::fs::write(&nt,"<urn:s> <urn:p> \"x\"@en .\n<urn:s> <urn:p> \"x\"@en .\n_:b <urn:p> \"7\"^^<http://www.w3.org/2001/XMLSchema#integer> .\n").unwrap();
    let exe=env!("CARGO_BIN_EXE_triplelight");let mut answers=Vec::new();
    for (name,flags,expected) in [("fast",vec!["--build-memory-mb=1024","--orders=6"],"in-memory"),("ext",vec!["--build-external","--build-memory-mb=1024"],"external sort")] {
        let dir=root.join(name);let result=Command::new(exe).arg("build-disk").arg(&nt).arg(&dir).args(flags).output().unwrap();
        assert!(result.status.success(),"{}",String::from_utf8_lossy(&result.stderr));assert!(String::from_utf8_lossy(&result.stderr).contains(expected));
        let result=Command::new(exe).arg("query").arg(&dir).arg("SELECT ?o WHERE { ?s <urn:p> ?o } ORDER BY ?o").arg("--disk").output().unwrap();
        assert!(result.status.success());answers.push(result.stdout);
    }
    assert_eq!(answers[0],answers[1]);
    let bad=Command::new(exe).arg("build-disk").arg(&nt).arg(root.join("bad")).arg("--build-memory-mb=0").output().unwrap();assert!(!bad.status.success());
    std::fs::remove_dir_all(root).unwrap();
}

#[test]
fn disk_build_help_explains_advisory_memory_and_worker_controls() {
    let output = std::process::Command::new(env!("CARGO_BIN_EXE_triplelight"))
        .args(["build-disk", "--help"]).output().unwrap();
    assert!(output.status.success());
    let text = String::from_utf8(output.stdout).unwrap();
    assert!(text.contains("--parallel-load=N"));
    assert!(text.contains("--build-memory-mb=N"));
    assert!(text.contains("not a process RSS limit"));
}

/// A store the memory budget refuses at open stops `serve --disk` with exit code 3 and one line naming the bytes, never
/// a panic: a harness reports it as a refusal, not a crash (#192). The byte limit is a debug-build test override.
#[cfg(feature = "server")]
#[test]
fn a_store_over_the_memory_budget_is_refused_with_one_line_and_exit_3() {
    let root=std::env::temp_dir().join(format!("triplelight-disk-refused-{}",std::process::id()));
    let _ = std::fs::remove_dir_all(&root);
    std::fs::create_dir(&root).unwrap();
    let nt=root.join("input.nt");let snapshot=root.join("snapshot");
    std::fs::write(&nt,"<urn:s> <urn:p> \"refused\" .\n").unwrap();
    let exe=env!("CARGO_BIN_EXE_triplelight");
    let built=Command::new(exe).arg("build-disk").arg(&nt).arg(&snapshot).arg("--parallel-load=1").output().unwrap();
    assert!(built.status.success(),"{}",String::from_utf8_lossy(&built.stderr));
    let out=Command::new(exe).arg("serve").arg(&snapshot).arg("0").arg("--disk")
        .env("TRIPLELIGHT_TEST_MEMORY_LIMIT_BYTES","1").output().unwrap();
    let stderr=String::from_utf8_lossy(&out.stderr);
    assert_eq!(out.status.code(), Some(3), "{stderr}");
    assert!(!stderr.contains("panicked"), "{stderr}");
    let refusals: Vec<&str> = stderr.lines().filter(|l| l.starts_with("cannot open ")).collect();
    assert_eq!(refusals.len(), 1, "{stderr}");
    let line = refusals[0];
    assert!(line.starts_with(&format!("cannot open disk snapshot {}: store directories need ", snapshot.display())), "{line}");
    assert!(line.ends_with("over the memory budget of 1 bytes: open refused"), "{line}");
    assert_eq!(stderr.lines().last(), Some(line), "the refusal is the last line: {stderr}");
    std::fs::remove_dir_all(root).unwrap();
}
