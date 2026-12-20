use std::io::Write;
use std::process::{Command, Output, Stdio};

fn shell(args: &[&str], input: &str) -> Output {
    let mut child = Command::new(env!("CARGO_BIN_EXE_triplelight"))
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all(input.as_bytes())
        .unwrap();
    child.wait_with_output().unwrap()
}

fn stdout(out: Output) -> String {
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    String::from_utf8(out.stdout).unwrap()
}

#[test]
fn shell_preserves_sparql_terms_across_lines_and_statements() {
    let out = shell(
        &[],
        r#"
# semicolon in a comment ;
INSERT DATA {
  <urn:item;x> <urn:p> """first;
.mode json
last""" ;
    <urn:other> "value" .
}; # close the INSERT
SELECT ?s WHERE { ?s <urn:p> ?o }; ASK { <urn:item;x> <urn:other> "value" };
SELECT ?o WHERE { <urn:item;x> <urn:p> ?o }
"#,
    );
    let text = stdout(out);
    assert_eq!(
        text,
        concat!(
            "?s\n<urn:item;x>\n",
            "{\"head\":{},\"boolean\":true}\n",
            "?o\n\"first;\\n.mode json\\nlast\"\n",
        )
    );
}

#[test]
fn shell_reads_scripts_and_reopens_durable_stores() {
    let temp = std::env::temp_dir().join(format!("triplelight-shell-{}", std::process::id()));
    std::fs::create_dir(&temp).unwrap();
    let store = temp.join("my store");
    let data = temp.join("my data.nt");
    let script = temp.join("my script.rq");
    std::fs::write(&data, "<urn:item> <urn:p> \"original\" .\n").unwrap();
    std::fs::write(
        &script,
        format!(
            r#"
.open "{}"
.open "{}"
.import "{}"
INSERT DATA {{ <urn:item> <urn:p> "added" }};
.mode csv
SELECT ?o WHERE {{ <urn:item> <urn:p> ?o }} ORDER BY ?o;
"#,
            store.display(),
            store.display(),
            data.display()
        ),
    )
    .unwrap();
    let input = format!(
        ".read \"{}\"\n.quit\nSELECT * WHERE {{}};\n",
        script.display()
    );
    assert_eq!(
        stdout(shell(&["shell"], &input)),
        "o\r\nadded\r\noriginal\r\n"
    );

    let count = "SELECT (COUNT(*) AS ?n) WHERE { <urn:item> <urn:p> ?o }";
    let store = store.to_str().unwrap();
    assert_eq!(
        stdout(shell(&["shell", store, "--mode", "csv", "-c", count], "")),
        "n\r\n2\r\n"
    );

    let update = r#"INSERT DATA { <urn:item> <urn:p> "rolled back" }; DROP GRAPH <urn:absent>"#;
    let failed = shell(&["shell", store, "-c", update], "");
    assert!(!failed.status.success());
    assert_eq!(
        stdout(shell(&["shell", store, "--mode", "csv", "-c", count], "")),
        "n\r\n2\r\n"
    );
    std::fs::remove_dir_all(&temp).unwrap();
}

#[test]
fn shell_prints_box_and_keeps_timing_out_of_results() {
    let out = shell(
        &["shell"],
        ".mode box\n.timer on\nSELECT ?v WHERE { VALUES ?v { \"東\" } };\n",
    );
    assert!(String::from_utf8_lossy(&out.stderr).contains("Time: "));
    let text = stdout(out);
    assert!(text.contains("| ?v"), "{text}");
    assert!(text.contains("| \"東\" |"), "{text}");
    assert!(text.ends_with("(1 row)\n"), "{text}");
}

#[test]
fn shell_batch_stops_at_a_bad_statement() {
    let out = shell(&["shell"], "SELECT ???;\nASK {};\n");
    assert!(!out.status.success());
    assert!(out.stdout.is_empty());
    assert!(String::from_utf8_lossy(&out.stderr).contains("line 1: syntax error"));
}

#[test]
fn shell_opens_a_bare_store_name_and_runs_ordered_startup_commands() {
    let root =
        std::env::temp_dir().join(format!("triplelight-shell-startup-{}", std::process::id()));
    std::fs::create_dir(&root).unwrap();
    std::fs::write(
        root.join("init.rq"),
        "INSERT DATA { <urn:s> <urn:p> \"value\" };\n",
    )
    .unwrap();
    std::fs::write(
        root.join("read.rq"),
        ".output results.csv\nSELECT ?o WHERE { <urn:s> <urn:p> ?o };\n.output\n",
    )
    .unwrap();

    let query = "SELECT ?o WHERE { <urn:s> <urn:p> ?o }";
    let out = Command::new(env!("CARGO_BIN_EXE_triplelight"))
        .current_dir(&root)
        .args([
            "my-store",
            "-csv",
            "-c",
            ".once first.csv",
            "-c",
            query,
            "-f",
            "read.rq",
            "-json",
            "-c",
            query,
            "-init",
            "init.rq",
        ])
        .output()
        .unwrap();
    let text = stdout(out);
    assert!(text.starts_with("{\"head\":"), "{text}");
    assert!(text.contains("\"value\":\"value\""), "{text}");
    assert_eq!(
        std::fs::read(root.join("first.csv")).unwrap(),
        b"o\r\nvalue\r\n"
    );
    assert_eq!(
        std::fs::read(root.join("results.csv")).unwrap(),
        b"o\r\nvalue\r\n"
    );
    assert!(root.join("my-store/CURRENT").is_file());
    let out = shell(
        &["-batch", "-cmd", ".mode csv"],
        "SELECT ?n WHERE { VALUES ?n { 7 } };\n",
    );
    assert_eq!(stdout(out), "n\r\n7\r\n");
    std::fs::remove_dir_all(root).unwrap();
}

#[test]
fn shell_does_not_initialize_a_store_in_an_unrelated_directory() {
    let root = std::env::temp_dir().join(format!(
        "triplelight-shell-unrelated-{}",
        std::process::id()
    ));
    std::fs::create_dir_all(root.join("base-0")).unwrap();
    std::fs::write(root.join("base-0/data"), "keep").unwrap();
    std::fs::write(root.join("LOCK"), "unrelated lock").unwrap();
    let out = shell(&[root.to_str().unwrap(), "-c", "ASK {}"], "");
    assert!(!out.status.success());
    assert!(String::from_utf8_lossy(&out.stderr).contains("not an empty directory"));
    assert_eq!(std::fs::read(root.join("base-0/data")).unwrap(), b"keep");
    assert_eq!(std::fs::read(root.join("LOCK")).unwrap(), b"unrelated lock");
    assert!(!root.join("CURRENT").exists());
    std::fs::remove_dir_all(root).unwrap();
}

#[test]
fn delimited_modes_preserve_computed_terms_duplicates_and_typed_escaping() {
    let query = r#"SELECT ?x ?s ?missing WHERE { VALUES (?x ?s ?missing) {
        ( <urn:one,é> "a,\"b\"\n\tα"@fr UNDEF )
        ( <urn:two> -3.5 UNDEF )
        ( <urn:two> -3.5 UNDEF )
    } } ORDER BY ?x"#;
    let run = |format| stdout(shell(&["shell", ":memory:", format, "-c", query], ""));
    assert_eq!(
        run("-csv"),
        "x,s,missing\r\n\"urn:one,é\",\"a,\"\"b\"\"\n\tα\",\r\nurn:two,-3.5,\r\nurn:two,-3.5,\r\n",
    );
    assert_eq!(
        run("-tsv"),
        "?x\t?s\t?missing\n<urn:one,é>\t\"a,\\\"b\\\"\\n\\tα\"@fr\t\n<urn:two>\t-3.5\t\n<urn:two>\t-3.5\t\n",
    );
}
