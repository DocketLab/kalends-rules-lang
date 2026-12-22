//! The command line (spec §12), run as a user runs it. `krc check` is tested here with stand-in
//! runners; CI also runs it with the engine on the sample and test packs (D-11).

use std::fs;
use std::path::PathBuf;
use std::process::{Command, Output};

const SAMPLE: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/samples/xx-example");

fn krc(args: &[&str], runner_env: Option<&str>) -> Output {
    let mut command = Command::new(env!("CARGO_BIN_EXE_krc"));
    command.args(args).env_remove("KRC_RUNNER");
    if let Some(r) = runner_env {
        command.env("KRC_RUNNER", r);
    }
    command.output().unwrap()
}

fn text(bytes: &[u8]) -> String {
    String::from_utf8_lossy(bytes).into_owned()
}

/// A fresh scratch directory for one test.
fn scratch(name: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("krc-test-{}-{name}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).unwrap();
    dir
}

#[test]
fn check_hands_the_compiled_pack_to_the_runner() {
    // spec §12.3: `<command> <file>`, the file named after the pack, output shown
    let out = krc(&["check", SAMPLE, "--runner", "cat"], None);
    assert!(out.status.success(), "{}", text(&out.stderr));
    let shown = text(&out.stdout);
    assert!(shown.contains("name: \"xx-example\"") && shown.contains("checksum: \"sha256:"), "{shown}");
}

#[test]
fn check_exits_with_the_runner_s_status() {
    // spec §12.3
    assert_eq!(krc(&["check", SAMPLE, "--runner", "false"], None).status.code(), Some(1));
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let dir = scratch("status");
        let script = dir.join("runner.sh");
        fs::write(&script, "#!/bin/sh\necho \"judged $1\"\nexit 3\n").unwrap();
        fs::set_permissions(&script, fs::Permissions::from_mode(0o755)).unwrap();
        let out = krc(&["check", SAMPLE, "--runner", script.to_str().unwrap()], None);
        assert_eq!(out.status.code(), Some(3));
        let judged = text(&out.stdout);
        let file = judged.trim().trim_start_matches("judged ");
        assert!(file.ends_with("/xx-example.yaml"), "{judged}");
        assert!(!PathBuf::from(file).exists(), "the temporary pack was not removed");
    }
}

#[test]
fn check_takes_the_runner_from_the_environment_and_the_option_wins() {
    // spec §12.3
    assert!(krc(&["check", SAMPLE], Some("true")).status.success());
    assert!(krc(&["check", SAMPLE, "--runner", "true"], Some("false")).status.success());
    assert!(!krc(&["check", SAMPLE, "--runner", "false"], Some("true")).status.success());
}

#[test]
fn check_without_a_runner_never_reports_success() {
    // spec §12.3
    let out = krc(&["check", SAMPLE], None);
    assert_eq!(out.status.code(), Some(1));
    assert!(text(&out.stderr).contains("no runner is configured"));
    let missing = krc(&["check", SAMPLE, "--runner", "krc-no-such-runner"], None);
    assert_eq!(missing.status.code(), Some(1));
    assert!(text(&missing.stderr).contains("cannot run the runner"));
}

#[test]
fn check_does_not_run_the_runner_on_a_refused_pack() {
    // spec §12.3: a refused pack is reported as compile reports it
    let dir = scratch("refused");
    fs::write(dir.join("pack.krl"), "pack x\n").unwrap();
    let out = krc(&["check", dir.to_str().unwrap(), "--runner", "cat"], None);
    assert_eq!(out.status.code(), Some(1));
    assert!(text(&out.stdout).is_empty(), "the runner ran");
    assert!(text(&out.stderr).contains("does not state"));
}

#[test]
fn misuse_exits_2() {
    // spec §12.4
    for args in [
        &["check"][..],
        &["check", SAMPLE, "--runner"],
        &["check", SAMPLE, "--verbose"],
        &["compile", SAMPLE],
        &["frobnicate"],
    ] {
        assert_eq!(krc(args, None).status.code(), Some(2), "{args:?}");
    }
}

#[test]
fn compile_check_detects_a_stale_pack() {
    // spec §12.1
    let dir = scratch("stale");
    let pack = dir.join("xx.yaml");
    let pack = pack.to_str().unwrap();
    assert!(krc(&["compile", SAMPLE, "-o", pack], None).status.success());
    assert!(krc(&["compile", "--check", SAMPLE, "-o", pack], None).status.success());
    fs::write(pack, "stale\n").unwrap();
    let out = krc(&["compile", "--check", SAMPLE, "-o", pack], None);
    assert_eq!(out.status.code(), Some(1));
    assert!(text(&out.stderr).contains("is not what the sources compile to"));
}
