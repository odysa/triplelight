use super::common::{Fixture, LONG, QUERIES, bag, worker_bridge};
use serde_json::Value;
use std::{
    fs,
    io::{BufRead, BufReader, Read, Write},
    net::{Ipv4Addr, SocketAddr, TcpListener, TcpStream},
    process::{Child, Stdio},
    sync::mpsc,
    thread,
    time::Duration,
};

const WAIT: Duration = Duration::from_secs(30);

struct Worker {
    child: Child,
    address: SocketAddr,
    log: Option<thread::JoinHandle<()>>,
}

impl Drop for Worker {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
        if let Some(log) = self.log.take() {
            let _ = log.join();
        }
    }
}

impl Worker {
    fn spawn(fixture: &Fixture) -> Self {
        let address = TcpListener::bind((Ipv4Addr::LOCALHOST, 0))
            .unwrap()
            .local_addr()
            .unwrap();
        let scratch = fixture.terms.parent().unwrap().join("scratch");
        fs::create_dir(&scratch).unwrap();
        let child = fixture
            .worker("http::loopback_read_only")
            .env("TL_STRIPPED_HTTP_PORT", address.port().to_string())
            .env("TRIPLELIGHT_HOST", "127.0.0.1")
            .env_remove("TRIPLELIGHT_TRACE_BLOCK_CACHE")
            .env("TRIPLELIGHT_SCRATCH_DIR", scratch)
            .stderr(Stdio::piped())
            .spawn()
            .unwrap();
        let mut worker = Self {
            child,
            address,
            log: None,
        };
        let reader = BufReader::new(worker.child.stderr.take().unwrap());
        let (send, ready) = mpsc::channel();
        worker.log = Some(thread::spawn(move || {
            for line in reader.lines().map_while(Result::ok) {
                if line == format!("serving SPARQL at http://{address}/sparql") {
                    let _ = send.send(());
                }
                eprintln!("{line}");
            }
        }));
        ready
            .recv_timeout(WAIT)
            .expect("loopback child failed to bind");
        worker
    }

    fn post(&self, path: &str, content_type: &str, body: &str) -> (u16, Vec<u8>) {
        let mut conn = TcpStream::connect_timeout(&self.address, WAIT).unwrap();
        conn.set_read_timeout(Some(WAIT)).unwrap();
        conn.set_write_timeout(Some(WAIT)).unwrap();
        write!(conn, "POST {path} HTTP/1.1\r\nHost: {}\r\nConnection: close\r\nContent-Type: {content_type}\r\nAccept: application/sparql-results+json\r\nContent-Length: {}\r\n\r\n{body}", self.address,body.len()).unwrap();
        let mut input = BufReader::new(conn);
        let mut status = String::new();
        input.read_line(&mut status).unwrap();
        let status = status.split_whitespace().nth(1).unwrap().parse().unwrap();
        let mut size = None;
        let mut chunked = false;
        loop {
            let mut line = String::new();
            assert!(input.read_line(&mut line).unwrap() > 0);
            if line == "\r\n" {
                break;
            }
            let (key, value) = line.split_once(':').unwrap();
            if key.eq_ignore_ascii_case("Content-Length") {
                size = Some(value.trim().parse::<usize>().unwrap());
            } else if key.eq_ignore_ascii_case("Transfer-Encoding") {
                assert!(value.trim().eq_ignore_ascii_case("chunked"));
                chunked = true;
            }
        }
        let mut bytes = Vec::new();
        if chunked {
            assert!(size.is_none());
            loop {
                let mut line = String::new();
                input.read_line(&mut line).unwrap();
                let n = usize::from_str_radix(line.trim(), 16).unwrap();
                let start = bytes.len();
                bytes.resize(start + n, 0);
                input.read_exact(&mut bytes[start..]).unwrap();
                let mut end = [0; 2];
                input.read_exact(&mut end).unwrap();
                assert_eq!(&end, b"\r\n");
                if n == 0 {
                    break;
                }
            }
        } else {
            bytes.resize(size.expect("response needs a length"), 0);
            input.read_exact(&mut bytes).unwrap();
        }
        (status, bytes)
    }

    fn result(&self, query: &str) -> Value {
        let (code, bytes) = self.post("/sparql", "application/sparql-query", query);
        assert_eq!(code, 200, "{query}");
        bag(serde_json::from_slice(&bytes).unwrap())
    }
}

#[test]
fn loopback_read_only() {
    if let Some(bridge) = worker_bridge() {
        let port = std::env::var("TL_STRIPPED_HTTP_PORT")
            .unwrap()
            .parse()
            .unwrap();
        bridge::serve(bridge, port, WAIT, 64).unwrap();
        return;
    }
    let fixture = Fixture::new();
    let worker = Worker::spawn(&fixture);
    for (&query, expected) in QUERIES.iter().zip(&fixture.expected) {
        assert_eq!(&worker.result(query), expected, "{query}");
    }
    let long = worker.result(LONG);
    let rows = long["results"]["bindings"].as_array().unwrap();
    assert_eq!(rows.len(), 8201);
    let mut actual: Vec<_> = rows
        .iter()
        .map(|row| {
            let v = &row["s"];
            assert_eq!(v["type"], "uri");
            v["value"]
                .as_str()
                .unwrap()
                .strip_prefix("urn:item:")
                .unwrap()
                .parse::<usize>()
                .unwrap()
        })
        .collect();
    actual.sort_unstable();
    assert!(actual.into_iter().eq(0..8201));

    let (code, body) = worker.post(
        "/sparql",
        "application/sparql-query",
        "CONSTRUCT { ?s <urn:copy> ?o } WHERE { ?s <urn:edge> ?o }",
    );
    assert_eq!(code, 200);
    let graph = String::from_utf8(body).unwrap();
    let mut triples: Vec<_> = graph.lines().collect();
    triples.sort_unstable();
    assert_eq!(
        triples,
        [
            "<urn:last> <urn:copy> <urn:middle> .",
            "<urn:middle> <urn:copy> <urn:last> .",
            "<urn:start> <urn:copy> <urn:last> .",
            "<urn:start> <urn:copy> <urn:middle> .",
        ]
    );
    let update = "INSERT DATA { <urn:start> <urn:edge> <urn:start> }";
    for (path, media) in [
        ("/update", "application/sparql-update"),
        ("/sparql", "application/sparql-query"),
    ] {
        let (code, _) = worker.post(path, media, update);
        assert!(
            matches!(code, 400 | 403 | 405 | 501),
            "unexpected update status {code}"
        );
    }
    assert_eq!(
        worker.result("ASK { <urn:start> <urn:edge> <urn:start> }")["boolean"],
        false
    );
    thread::scope(|scope| {
        for i in [0, 1, 3, 6] {
            let w = &worker;
            let expected = &fixture.expected[i];
            scope.spawn(move || assert_eq!(&w.result(QUERIES[i]), expected));
        }
    });
    drop(worker);
    assert!(!fixture.base.exists());
    fixture.check_trace();
}
