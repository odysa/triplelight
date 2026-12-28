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
    let verify=Command::new(exe).arg("verify").arg(&snapshot).output().unwrap();
    assert!(verify.status.success(),"{}",String::from_utf8_lossy(&verify.stderr));
    let scratch = root.join("verification scratch");
    std::fs::create_dir(&scratch).unwrap();
    let marker = scratch.join("existing");
    std::fs::write(&marker, b"preserve").unwrap();
    let run = |args: &[&str]| Command::new(exe).arg("verify").arg(&snapshot).args(args).output().unwrap();
    for result in [
        run(&["--scratch", scratch.to_str().unwrap()]),
        run(&[&format!("--scratch={}", scratch.display())]),
        run(&["--cache-mb=128"]),
        run(&["--cache-mb", "1", "--scratch", scratch.to_str().unwrap()]),
        run(&[&format!("--scratch={}", scratch.display()), "--cache-mb=128"]),
    ] {
        assert!(result.status.success(), "{}", String::from_utf8_lossy(&result.stderr));
        assert_eq!(result.stdout, verify.stdout);
    }
    for arg in ["--scratch", "--scratch=", "--unknown", "--cache-mb", "--cache-mb=0", "--cache-mb=bad"] {
        assert_eq!(run(&[arg]).status.code(), Some(2));
    }
    for flags in [["--cache-mb=2", "--cache-mb=3"], ["--scratch=a", "--scratch=b"], ["--scratch", "--cache-mb=128"]] {
        assert_eq!(run(&flags).status.code(), Some(2));
    }
    for invalid in [&snapshot, &marker, &root.join("missing")] {
        assert_eq!(run(&["--scratch", invalid.to_str().unwrap()]).status.code(), Some(1));
    }
    assert_eq!(std::fs::read(marker).unwrap(), b"preserve");
    assert_eq!(std::fs::read_dir(scratch).unwrap().count(), 1);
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
    assert_eq!(second.status.code(), Some(1));
    let error = String::from_utf8_lossy(&second.stderr);
    assert!(error.contains("disk build failed") && !error.contains("panicked"), "{error}");
    std::fs::remove_dir_all(root).unwrap();
}

#[cfg(feature = "server")]
#[test]
fn disk_server_restarts_and_answers_without_original_input() {
    use std::io::{Read, Write};
    use std::net::{TcpListener, TcpStream};
    use std::time::{Duration, Instant};
    struct ChildGuard(std::process::Child);
    impl Drop for ChildGuard {
        fn drop(&mut self) { let _ = self.0.kill(); let _ = self.0.wait(); }
    }
    let root=std::env::temp_dir().join(format!("triplelight-disk-server-{}",std::process::id()));
    std::fs::create_dir(&root).unwrap();
    let nt=root.join("input.nt");let snapshot=root.join("snapshot");
    std::fs::write(&nt,"<urn:s> <urn:p> \"persisted\" .\n").unwrap();
    let exe=env!("CARGO_BIN_EXE_triplelight");
    let out=Command::new(exe).arg("build-disk").arg(&nt).arg(&snapshot).arg("--parallel-load=1").output().unwrap();
    assert!(out.status.success(),"{}",String::from_utf8_lossy(&out.stderr));
    std::fs::remove_file(nt).unwrap();
    for _ in 0..2 {
        let listener=TcpListener::bind("127.0.0.1:0").unwrap(); let port=listener.local_addr().unwrap().port(); drop(listener);
        let child=Command::new(exe).arg("serve").arg(&snapshot).arg(port.to_string()).arg("--disk").stdout(std::process::Stdio::null()).stderr(std::process::Stdio::null()).spawn().unwrap();
        let mut child=ChildGuard(child); let deadline=Instant::now()+Duration::from_secs(10);
        // Retry the whole request until the deadline: right after start-up a connection can be accepted and then
        // reset (seen once on a Linux CI runner during the second restart). A server that never answers still fails.
        let q="SELECT ?o WHERE { <urn:s> <urn:p> ?o }";
        let response=loop {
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
                Ok(r) if !r.is_empty() => break r,
                _ if Instant::now()<deadline => std::thread::sleep(Duration::from_millis(20)),
                other => panic!("server did not answer: {other:?}, status {:?}",child.0.try_wait()),
            }
        };
        assert!(response.starts_with("HTTP/1.1 200") || response.starts_with("HTTP/1.0 200"),"{response}");
        assert!(response.contains("persisted"),"{response}");
        drop(child);
    }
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
    assert!(text.contains("up to 8 workers"));
    assert!(text.contains("one per retained order (4 or 6)"));
    assert!(text.contains("--build-memory-mb=N"));
    assert!(text.contains("not a process RSS limit"));
}

#[test]
fn build_disk_reports_invalid_options_and_data_without_panicking() {
    let root = std::env::temp_dir().join(format!("triplelight-build-errors-{}", std::process::id()));
    std::fs::create_dir(&root).unwrap();
    let run = |name: &str, flag: &str, code: i32, message: &str| {
        let dest = root.join(format!("{name}-{flag}"));
        let result = Command::new(env!("CARGO_BIN_EXE_triplelight")).arg("build-disk")
            .arg(root.join(name)).arg(&dest).arg(flag).output().unwrap();
        let error = String::from_utf8_lossy(&result.stderr);
        assert_eq!(result.status.code(), Some(code), "{error}");
        assert!(error.contains(message) && !error.contains("panicked"), "{error}");
        assert!(!dest.join("MANIFEST").exists());
    };
    for value in ["0", "invalid", ""] {
        run("missing.nt", &format!("--parallel-load={value}"), 2, "--parallel-load");
    }
    run("missing.nt", "--parallel-load", 2, "--parallel-load");
    run("missing.nt", "--parallel-load=2", 1, "disk build failed");
    for name in ["bad.nt", "bad.ttl"] {
        std::fs::write(root.join(name), "not a triple\n").unwrap();
        run(name, "--parallel-load=1", 1, "disk build failed");
    }
    run("bad.nt", "--parallel-load=4", 1, "disk build failed");
    run("bad.ttl", "--parallel-load=4", 2, "N-Triples only");
    std::fs::remove_dir_all(root).unwrap();
}

#[cfg(unix)]
#[test]
fn piped_triples_are_read_once_and_build_the_same_indexes() {
    use std::io::Write;
    use std::process::Stdio;
    let root = std::env::temp_dir().join(format!("triplelight-piped-{}", std::process::id()));
    std::fs::create_dir(&root).unwrap();
    let exe = env!("CARGO_BIN_EXE_triplelight");
    let data = b"<urn:s> <urn:p> <urn:x> .\r\n<urn:s> <urn:p> <urn:x> .\n<urn:z> <urn:p> \"a\"@en .";
    let nt = root.join("input.nt");
    std::fs::write(&nt, data).unwrap();
    let pipe = |args: &[&str], bytes: &[u8]| {
        let mut child = Command::new(exe).args(args).current_dir(&root)
            .stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::piped()).spawn().unwrap();
        child.stdin.take().unwrap().write_all(bytes).unwrap();
        child.wait_with_output().unwrap()
    };
    for orders in ["--orders=4", "--orders=6"] {
        let expected = root.join(format!("regular{orders}"));
        let actual = root.join(format!("piped{orders}"));
        let full = Command::new(exe).arg("build-disk").arg(&nt).arg(&expected)
            .args([orders, "--parallel-load=1", "--build-external"]).output().unwrap();
        assert!(full.status.success(), "{}", String::from_utf8_lossy(&full.stderr));
        let streamed = pipe(&["build-disk", "/dev/stdin", actual.to_str().unwrap(), orders, "--parallel-load=4"], data);
        assert!(streamed.status.success(), "{}", String::from_utf8_lossy(&streamed.stderr));
        assert!(String::from_utf8_lossy(&streamed.stderr).contains("external sort"));
        for file in std::fs::read_dir(&expected).unwrap() {
            let entry = file.unwrap();
            assert_eq!(std::fs::read(entry.path()).unwrap(), std::fs::read(actual.join(entry.file_name())).unwrap());
        }
        assert!(Command::new(exe).arg("verify").arg(&actual).output().unwrap().status.success());
    }
    // Cross the reader buffer boundary, including a final partial line.
    let mut large = b"<urn:t> <urn:p> <urn:o> .\n".repeat(12_000);
    large.extend_from_slice(b"<urn:final> <urn:p> <urn:o> .");
    let parsed = pipe(&["query", "/dev/stdin", "SELECT ?s WHERE { ?s <urn:p> ?o }", "--parallel-load=4"], &large);
    assert!(parsed.status.success() && String::from_utf8_lossy(&parsed.stdout).contains("urn:final"));
    large.extend_from_slice(b"\ninvalid");
    let bad = pipe(&["build-disk", "/dev/stdin", "malformed", "--parallel-load=4"], &large);
    assert!(!bad.status.success());
    assert!(!root.join("malformed/MANIFEST").exists());
    let count = pipe(&["query", "/dev/stdin", "SELECT ?s WHERE { ?s <urn:p> ?o }", "--parallel-load=4"], data);
    assert!(count.status.success(), "{}", String::from_utf8_lossy(&count.stderr));
    let text = String::from_utf8(count.stdout).unwrap();
    assert!(text.contains("urn:s") && text.contains("urn:z"), "{text}");
    std::fs::remove_dir_all(root).unwrap();
}

#[cfg(unix)]
#[test]
fn redirected_regular_input_agrees_with_the_path_and_rejects_a_bad_first_line() {
    use std::fs::{self, File};

    let root = std::env::temp_dir().join(format!("tl-redirect-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let exe = env!("CARGO_BIN_EXE_triplelight");
    let file = root.join("input.nt");
    // Cross the reader buffer and the shard cuts. Losing an aligned chunk
    // of otherwise valid statements must be detected too.
    use std::io::Write;
    let mut data = Vec::new();
    let comment = "x".repeat(72);
    for i in 0..12_000 {
        write!(data, "<urn:s{i}> <urn:p> <urn:b> . #{comment}\r\n").unwrap();
    }
    assert!(data.len() > 1 << 20);
    data.extend_from_slice(b"<urn:last> <urn:p> <urn:c> .");
    fs::write(&file, &data).unwrap();
    let redirected = |command: &str, args: &[&str]| {
        Command::new(exe).current_dir(&root).args([command, "/dev/stdin"]).args(args)
            .stdin(File::open(&file).unwrap()).output().unwrap()
    };
    let query = "SELECT ?s WHERE { ?s <urn:p> ?o } ORDER BY ?s";
    let expected = Command::new(exe).arg("query").arg(&file).args([query, "--parallel-load=1"]).output().unwrap();
    let actual = redirected("query", &[query, "--parallel-load=4"]);
    assert!(expected.status.success() && actual.status.success(), "{}", String::from_utf8_lossy(&actual.stderr));
    assert_eq!(String::from_utf8_lossy(&actual.stdout).matches("urn:s").count(), 12_000);
    assert_eq!(expected.stdout, actual.stdout);
    for orders in ["--orders=4", "--orders=6"] {
        let reference = root.join(format!("reference{orders}"));
        let got = root.join(format!("actual{orders}"));
        let regular = Command::new(exe).arg("build-disk").arg(&file).arg(&reference)
            .args([orders, "--parallel-load=2"]).output().unwrap();
        let fd = redirected("build-disk", &[got.to_str().unwrap(), orders, "--parallel-load=2"]);
        assert!(regular.status.success() && fd.status.success(), "{}", String::from_utf8_lossy(&fd.stderr));
        for entry in fs::read_dir(reference).unwrap() {
            let entry = entry.unwrap();
            assert!(fs::read(entry.path()).unwrap() == fs::read(got.join(entry.file_name())).unwrap(), "{:?}", entry.file_name());
        }
    }
    fs::write(&file, [b"invalid\n".as_slice(), &data].concat()).unwrap();
    let rejected = redirected("build-disk", &["broken", "--parallel-load=4", "--build-external"]);
    assert!(!rejected.status.success());
    assert!(!root.join("broken/MANIFEST").exists());
    assert!(!redirected("query", &[query, "--parallel-load=4"]).status.success());
    fs::remove_dir_all(root).unwrap();
}
