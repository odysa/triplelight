//! Large SPARQL JSON answers stream: an HTTP/1.1 client gets a chunked body, an HTTP/1.0 client the same bytes closed by the
//! connection, and both are the complete answer. Runs only when the `server` feature is built.
use std::io::{Read, Write};
use std::net::TcpStream;
use std::process::Child;
use std::time::Duration;

use super::server_spawn::spawn_server;

/// Enough rows to span several serialization windows (at most 128K rows each) on any machine we run on.
const ROWS: usize = 450_000;

struct Server(Child, u16, std::path::PathBuf);
impl Drop for Server {
    fn drop(&mut self) { let _ = self.0.kill(); let _ = self.0.wait(); let _ = std::fs::remove_dir_all(&self.2); }
}

/// A server over `rows` triples. Each test names its own directory: tests run in parallel inside one process.
fn start(name: &str, rows: usize) -> Server {
    let dir = std::env::temp_dir().join(format!("tl-stream-{name}-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    let data = dir.join("data.nt");
    let mut nt = String::with_capacity(rows * 40);
    for i in 0..rows { nt.push_str(&format!("<urn:s{i}> <urn:p> \"v{i}\" .\n")) }
    std::fs::write(&data, nt).unwrap();
    let store = dir.join("store");
    // `--init` loads `rows` triples before the server binds, hence the long wait per attempt
    let (port, child) = spawn_server(&store, &["--init", data.to_str().unwrap()], &[], Duration::from_secs(120));
    Server(child, port, dir)
}

fn query(port: u16, version: &str, q: &str) -> Vec<u8> {
    query_with_accept(port, version, q, "application/sparql-results+json")
}

fn query_with_accept(port: u16, version: &str, q: &str, accept: &str) -> Vec<u8> {
    let mut s = TcpStream::connect(("127.0.0.1", port)).unwrap();
    s.set_read_timeout(Some(Duration::from_secs(120))).unwrap();
    write!(s, "POST /sparql HTTP/{version}\r\nHost: localhost\r\nContent-Type: application/sparql-query\r\nAccept: {accept}\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{q}", q.len()).unwrap();
    let mut r = Vec::new();
    s.read_to_end(&mut r).unwrap();
    r
}

/// Splits a response into its head and body, decoding a chunked body.
fn body_of(response: &[u8]) -> (String, Vec<u8>) {
    let at = response.windows(4).position(|w| w == b"\r\n\r\n").expect("response head") + 4;
    let head = String::from_utf8_lossy(&response[..at]).to_string();
    let raw = &response[at..];
    if !head.to_ascii_lowercase().contains("transfer-encoding: chunked") { return (head, raw.to_vec()) }
    let (mut out, mut rest) = (Vec::new(), raw);
    loop {
        let eol = rest.windows(2).position(|w| w == b"\r\n").expect("chunk size line");
        let size = usize::from_str_radix(std::str::from_utf8(&rest[..eol]).unwrap().split(';').next().unwrap().trim(), 16).unwrap();
        rest = &rest[eol + 2..];
        if size == 0 { break }
        out.extend_from_slice(&rest[..size]);
        rest = &rest[size + 2..];
    }
    (head, out)
}

fn count(haystack: &[u8], needle: &[u8]) -> usize {
    let (mut n, mut at) = (0, 0);
    while let Some(i) = haystack[at..].windows(needle.len()).position(|w| w == needle) { n += 1; at += i + needle.len() }
    n
}

#[test]
fn a_large_json_answer_is_chunked_complete_and_identical_over_http_1_0() {
    let server = start("large", ROWS);
    let q = "SELECT ?s WHERE { ?s <urn:p> ?o }";
    let (head, chunked) = body_of(&query(server.1, "1.1", q));
    assert!(head.starts_with("HTTP/1.1 200"), "{head}");
    assert!(head.to_ascii_lowercase().contains("transfer-encoding: chunked"), "{head}");
    assert!(head.to_ascii_lowercase().contains("application/sparql-results+json"), "{head}");
    assert!(chunked.starts_with(br#"{"head":{"vars":["s"]},"results":{"bindings":[{"s":"#));
    assert!(chunked.ends_with(b"]}}"));
    assert_eq!(count(&chunked, br#"{"s":{"type":"uri""#), ROWS);
    // A client that cannot take chunks gets the same body, closed by the connection.
    let (head10, identity) = body_of(&query(server.1, "1.0", q));
    assert!(head10.starts_with("HTTP/1.1 200") || head10.starts_with("HTTP/1.0 200"), "{head10}");
    assert!(!head10.to_ascii_lowercase().contains("transfer-encoding: chunked"), "{head10}");
    assert_eq!(identity, chunked);
}

#[test]
fn delimited_negotiation_preserves_exact_fields_and_non_select_formats() {
    let server = start("delimited", 2);
    let post = |accept, query| body_of(&query_with_accept(server.1, "1.1", query, accept));
    let q = r#"SELECT ?s ?o ?text ?missing WHERE {
        ?s <urn:p> ?o VALUES (?text ?missing) { ("a,\"b\"\n\tα"@fr UNDEF) }
    } ORDER BY DESC(?s)"#;
    let (head, body) = post("text/csv, text/tab-separated-values;q=0.8", q);
    assert!(head.starts_with("HTTP/1.1 200"), "{head}");
    assert!(head.to_ascii_lowercase().contains("content-type: text/csv; charset=utf-8\r\n"), "{head}");
    assert_eq!(body, "s,o,text,missing\r\nurn:s1,v1,\"a,\"\"b\"\"\n\tα\",\r\nurn:s0,v0,\"a,\"\"b\"\"\n\tα\",\r\n".as_bytes());
    let (head, body) = post("text/csv;q=0, TEXT/TAB-SEPARATED-VALUES", q);
    assert!(head.to_ascii_lowercase().contains("content-type: text/tab-separated-values; charset=utf-8\r\n"), "{head}");
    assert_eq!(body, "?s\t?o\t?text\t?missing\n<urn:s1>\t\"v1\"\t\"a,\\\"b\\\"\\n\\tα\"@fr\t\n<urn:s0>\t\"v0\"\t\"a,\\\"b\\\"\\n\\tα\"@fr\t\n".as_bytes());
    let (head, body) = post("text/csv", "ASK { ?s <urn:p> ?o }");
    assert!(head.contains("application/sparql-results+json"), "{head}");
    assert_eq!(body, br#"{"head":{},"boolean":true}"#);
    let (head, body) = post("text/tab-separated-values", "CONSTRUCT { <urn:s0> <urn:p> ?o } WHERE { <urn:s0> <urn:p> ?o }");
    assert!(head.contains("application/n-triples"), "{head}");
    assert_eq!(body, b"<urn:s0> <urn:p> \"v0\" .\n");
    assert!(post("text/csv", "SELECT ?s WHERE {").0.starts_with("HTTP/1.1 400"));
}

#[test]
fn errors_before_the_first_byte_keep_their_status() {
    let server = start("errors", 10);
    let (head, _) = body_of(&query(server.1, "1.1", "SELECT ?s WHERE {"));
    assert!(head.starts_with("HTTP/1.1 400"), "{head}");
    let (head, body) = body_of(&query(server.1, "1.1", "SELECT ?s WHERE { ?s <urn:absent> ?o }"));
    assert!(head.starts_with("HTTP/1.1 200"), "{head}");
    assert!(head.to_ascii_lowercase().contains(&format!("content-length: {}\r\n", body.len())));
    assert_eq!(String::from_utf8(body).unwrap(), r#"{"head":{"vars":["s"]},"results":{"bindings":[]}}"#);
}

/// A partially written chunk must not be retried on drop. Retrying from the
/// start corrupts the body and can cost another full socket idle timeout.
#[test]
fn failed_stream_write_returns_an_error_without_panicking() {
    struct BrokenSocket { partial: bool, failed: bool }
    impl Write for BrokenSocket {
        fn write(&mut self, bytes: &[u8]) -> std::io::Result<usize> {
            assert!(!self.failed, "wrote again after a socket failure");
            if bytes.len() < 1024 { return Ok(bytes.len()) }
            if !self.partial {
                self.partial = true;
                return Ok(1024);
            }
            self.failed = true;
            Err(std::io::ErrorKind::BrokenPipe.into())
        }
        fn flush(&mut self) -> std::io::Result<()> { Ok(()) }
    }
    let socket = BrokenSocket { partial: false, failed: false };
    let body = std::io::repeat(b'x').take(256 * 1024);
    let response = tiny_http::Response::new(tiny_http::StatusCode(200), vec![], body, None, None);
    let error = response.raw_print(socket, tiny_http::HTTPVersion(1, 1), &[], false, None).unwrap_err();
    assert_eq!(error.kind(), std::io::ErrorKind::BrokenPipe);
}

#[test]
fn streamed_chunks_preserve_bytes_across_interrupted_and_short_reads() {
    struct InterruptOnce(bool);
    impl Read for InterruptOnce {
        fn read(&mut self, _: &mut [u8]) -> std::io::Result<usize> {
            if self.0 { return Ok(0) }
            self.0 = true;
            Err(std::io::ErrorKind::Interrupted.into())
        }
    }
    let data: Vec<_> = (0..=255u8).cycle().take(600_000).collect();
    for length in [None, Some(data.len())] {
        let body = (&data[..3]).chain(InterruptOnce(false)).chain(&data[3..]);
        let response = tiny_http::Response::new(tiny_http::StatusCode(200), vec![], body, length, None);
        let mut output = Vec::new();
        response.raw_print(&mut output, tiny_http::HTTPVersion(1, 1), &[], false, None).unwrap();
        assert!(body_of(&output).1 == data);
        assert!(output.ends_with(b"0\r\n\r\n"));
    }
}

#[test]
fn source_error_keeps_the_written_prefix_framed() {
    struct FailedReader;
    impl Read for FailedReader {
        fn read(&mut self, _: &mut [u8]) -> std::io::Result<usize> {
            Err(std::io::ErrorKind::InvalidData.into())
        }
    }
    let body = b"{".as_slice().chain(FailedReader);
    let response = tiny_http::Response::new(tiny_http::StatusCode(200), vec![], body, None, None);
    let mut output = Vec::new();
    let error = response.raw_print(&mut output, tiny_http::HTTPVersion(1, 1), &[], false, None).unwrap_err();
    assert_eq!(error.kind(), std::io::ErrorKind::InvalidData);
    assert_eq!(body_of(&output).1, b"{");
    assert!(output.ends_with(b"0\r\n\r\n"));
}

#[test]
fn direct_windows_match_eager_projection_and_pin_the_snapshot_during_updates() {
    use triplelight::exec::{Interrupt, MemoryBudget, Options, QueryResult, query_with, results::{JsonQuery, query_for_json, serialize_ids_v}};
    use triplelight::storage::{DiskBase, MemorySnapshot, Snapshot};
    use triplelight::store::{Store, StoreUpdate};

    fn check(s: &impl Snapshot, text: &str, between: impl FnOnce()) {
        let opts = Options { raw_ids: true, ..Default::default() };
        let QueryResult::Ids(rows) = query_with(s, text, &opts).unwrap() else { panic!("{text}") };
        let expected = serialize_ids_v(&rows, s, s.has_rdf12_terms()).unwrap();
        let JsonQuery::Scan(scan) = query_for_json(s, text, &opts).unwrap() else { panic!("eager: {text}") };
        assert_eq!(scan.content_type().contains("version=1.2"), s.has_rdf12_terms());
        let mut windows = scan.windows(s);
        let mut actual = windows.next().unwrap().unwrap().concat();
        assert!(!actual.ends_with("]}}"));
        between();
        for chunks in windows { actual.extend(chunks.unwrap()); }
        assert!(actual == expected, "mismatched projection for {text}");
    }

    // One formatting worker means an 8K window. Exercise an exact window
    // boundary, a partial final window, reordered columns and duplicate bags.
    rayon::ThreadPoolBuilder::new().num_threads(1).build().unwrap().install(|| {
        let mut nt = String::new();
        for i in 0..12_288 {
            nt.push_str(&format!("<urn:s{i}> <urn:p> <urn:o> .\n<urn:s> <urn:p{i}> <urn:o> .\n<urn:s> <urn:p> \"v{i} \\\"東京\\n\" .\n"));
        }
        #[cfg(feature = "rdf-12")]
        nt.push_str("<urn:s> <urn:p> \"test\"@en--ltr .\n");
        let queries = [
            "SELECT ?p ?s ?o { ?s ?p ?o }",
            "SELECT ?o ?s { ?s <urn:p> ?o }",
            "SELECT ?p { ?s ?p <urn:o> }",
            "SELECT ?p ?o { <urn:s> ?p ?o }",
            "SELECT ?p { <urn:s> ?p <urn:o> }",
            "SELECT ?s { ?s <urn:p> <urn:o> }",
            "SELECT ?o { <urn:s> <urn:p> ?o }",
        ];
        let mem = MemorySnapshot::from_ntriples(nt.as_bytes()).unwrap();
        for q in queries { check(&mem, q, || {}); }
        let opts = Options { raw_ids: true, ..Default::default() };
        for q in [
            "SELECT ?s { ?s <urn:p> ?s }",
            "SELECT ?missing { ?s <urn:p> ?o }",
            "SELECT ?s { ?s <urn:absent> ?o }",
            "SELECT DISTINCT ?s { ?s <urn:p> ?o }",
            "SELECT ?s { ?s ?p ?o } LIMIT 1",
            "SELECT ?s { ?s ?p ?o FILTER (isIRI(?o)) }",
            "SELECT ?o { <urn:s0> <urn:p> ?o }",
        ] {
            assert!(matches!(query_for_json(&mem, q, &opts), Ok(JsonQuery::Buffered(_))), "{q}");
        }
        let budget = MemoryBudget::new(32 << 20);
        let stop = Interrupt::new();
        for opts in [Options { memory_budget: Some(&budget), ..opts }, Options { interrupt: Some(&stop), ..opts }] {
            assert!(matches!(query_for_json(&mem, queries[5], &opts), Ok(JsonQuery::Buffered(_))));
        }
        stop.cancel();
        assert!(matches!(query_for_json(&mem, queries[5], &Options { interrupt: Some(&stop), ..opts }),
            Err(e) if e.kind == triplelight::exec::QueryErrorKind::Cancelled));

        // The disk base keeps four indexes. The subject/object prefix
        // reads OSP instead of SOP. Both old and new views must work.
        let dir = std::env::temp_dir().join(format!("tl-scan-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let input = dir.join("input.nt");
        std::fs::write(&input, nt).unwrap();
        let store = Store::open_with(dir.join("db"), Some(&input), Box::new(DiskBase { workers: 1 })).unwrap();
        check(&*store.snapshot(), queries[4], || {
            store.update("DELETE DATA { <urn:s> <urn:p9999> <urn:o> }; INSERT DATA { <urn:s> <urn:new> <urn:o> }").unwrap();
        });
        check(&*store.snapshot(), queries[4], || {});
        drop(store);
        std::fs::remove_dir_all(dir).unwrap();
    });
}

#[cfg(feature = "rdf-12")]
#[test]
fn file_servers_advertise_the_rdf_version_of_their_snapshot() {
    use std::process::Command;
    for (disk, trace) in [(false, false), (true, false), (true, true)] {
        for directional in [false, true] {
            let dir = std::env::temp_dir().join(format!(
                "tl-stream-version-{disk}-{directional}-{trace}-{}", std::process::id()
            ));
            std::fs::create_dir(&dir).unwrap();
            let data = dir.join("data.nt");
            let suffix = if directional { "--ltr" } else { "" };
            std::fs::write(&data, format!("<urn:s> <urn:p> \"hello\"@en{suffix} .\n")).unwrap();
            let source = if disk {
                let base = dir.join("base");
                assert!(Command::new(env!("CARGO_BIN_EXE_triplelight"))
                    .arg("build-disk").arg(&data).arg(&base).status().unwrap().success());
                base
            } else { data };
            let flags: &[&str] = if disk { &["--disk", "--no-stats"] } else { &["--no-stats"] };
            // Traced queries collect JSON eagerly. They must agree with the streamed path.
            let env: &[(&str, &str)] = if trace { &[("TRIPLELIGHT_TRACE_PHASES", "1")] } else { &[] };
            let (port, child) = super::server_spawn::spawn("serve", &source, flags, env, Duration::from_secs(60));
            let server = Server(child, port, dir);
            let (head, body) = body_of(&query(server.1, "1.1", "SELECT ?v WHERE { ?s <urn:p> ?v }"));
            assert!(head.starts_with("HTTP/1.1 200"), "{head}");
            let json = String::from_utf8(body).unwrap();
            assert!(json.contains(r#""value":"hello""#), "{json}");
            assert_eq!(json.contains(r#""its:dir":"ltr""#), directional, "{json}");
            assert_eq!(json.contains(r#""version":"1.2""#), directional, "{json}");
            assert_eq!(head.to_lowercase().contains("version=1.2"), directional, "{head}");
        }
    }
}
