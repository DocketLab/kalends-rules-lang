//! `krc`, the compiler of the Kalends rules language (spec §12).

use std::fs;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use krc::{Options, Source, compile};

const USAGE: &str = "\
krc: the compiler of the Kalends rules language

Usage:
  krc compile <pack directory> -o <file> [--allow-gaps]
      Compile the pack and write it to <file>.
  krc compile --check <pack directory> -o <file> [--allow-gaps]
      Exit with status 1 if <file> is not exactly what the sources compile to.
  krc fmt [--check] <file or directory>...
      Rewrite .krl files in the canonical layout; with --check, change nothing and
      exit with status 1 if a file is not in it.
  krc check <pack directory> [--runner <command>]
      Compile the pack and have the engine judge it: run <command> <pack file>
      (or $KRC_RUNNER) and exit with its status. The runner is the engine's
      `kalends-pack-check`, for example `uv run --project engine kalends-pack-check`.
  krc --version
  krc --help

--allow-gaps makes missing coverage a warning instead of an error, for drafts.";

/// Exit statuses (spec §12.4).
const REFUSED: u8 = 1;
const MISUSED: u8 = 2;

fn misuse(message: &str) -> ExitCode {
    eprintln!("krc: {message}\n\n{USAGE}");
    ExitCode::from(MISUSED)
}

/// Every `.krl` file named, or under a directory named, in byte order of its path.
fn krl_files(paths: &[&str]) -> Result<Vec<PathBuf>, String> {
    let mut out = Vec::new();
    let mut pending: Vec<PathBuf> = paths.iter().map(PathBuf::from).collect();
    while let Some(path) = pending.pop() {
        if path.is_dir() {
            let entries =
                fs::read_dir(&path).map_err(|e| format!("{}: cannot read the directory: {e}", path.display()))?;
            for entry in entries {
                pending.push(entry.map_err(|e| format!("{}: {e}", path.display()))?.path());
            }
        } else if path.extension().is_some_and(|e| e == "krl") || paths.iter().any(|p| Path::new(p) == path) {
            out.push(path);
        }
    }
    out.sort();
    out.dedup();
    Ok(out)
}

fn run_fmt(args: &[String]) -> ExitCode {
    let check = args.iter().any(|a| a == "--check");
    if let Some(other) = args.iter().find(|a| a.starts_with('-') && *a != "--check") {
        return misuse(&format!("unknown option {other}"));
    }
    let paths: Vec<&str> = args.iter().map(String::as_str).filter(|a| !a.starts_with('-')).collect();
    if paths.is_empty() {
        return misuse("fmt needs at least one file or directory");
    }
    let files = match krl_files(&paths) {
        Ok(f) => f,
        Err(message) => {
            eprintln!("{message}");
            return ExitCode::from(REFUSED);
        }
    };
    let mut failed = false;
    for path in files {
        let shown = path.display().to_string();
        let text = match fs::read(&path).map(String::from_utf8) {
            Ok(Ok(text)) => text,
            Ok(Err(_)) => {
                eprintln!("{shown}: the file is not UTF-8 text; left as it is");
                failed = true;
                continue;
            }
            Err(e) => {
                eprintln!("{shown}: cannot read the file: {e}");
                failed = true;
                continue;
            }
        };
        let formatted = match krc::fmt::format(&std::rc::Rc::from(shown.as_str()), &text) {
            Ok(f) => f,
            Err(diagnostics) => {
                for d in diagnostics {
                    eprintln!("{d}");
                }
                eprintln!("{shown}: left as it is, since it breaks the lexical rules");
                failed = true;
                continue;
            }
        };
        if formatted == text {
            continue;
        }
        if check {
            eprintln!("{shown} is not in the canonical layout: run `krc fmt {shown}`");
            failed = true;
        } else if let Err(e) = write_atomically(&shown, &formatted) {
            eprintln!("{shown}: cannot write the file: {e}");
            failed = true;
        }
    }
    if failed { ExitCode::from(REFUSED) } else { ExitCode::SUCCESS }
}

fn write_atomically(path: &str, text: &str) -> std::io::Result<()> {
    let temporary = format!("{path}.krc-tmp");
    fs::write(&temporary, text.as_bytes()).and_then(|()| fs::rename(&temporary, path)).inspect_err(|_| {
        let _ = fs::remove_file(&temporary);
    })
}

/// Every `.krl` file under the directory, with its path relative to it (spec §3).
fn read_sources(dir: &Path) -> Result<Vec<Source>, String> {
    let mut out = Vec::new();
    let mut pending = vec![PathBuf::new()];
    while let Some(relative) = pending.pop() {
        let entries = fs::read_dir(dir.join(&relative))
            .map_err(|e| format!("{}: cannot read the directory: {e}", dir.join(&relative).display()))?;
        for entry in entries {
            let entry = entry.map_err(|e| format!("{}: {e}", dir.display()))?;
            let path = relative.join(entry.file_name());
            let full = dir.join(&path);
            if full.is_dir() {
                pending.push(path);
            } else if path.extension().is_some_and(|e| e == "krl") {
                let bytes = fs::read(&full).map_err(|e| format!("{}: cannot read the file: {e}", full.display()))?;
                let text =
                    String::from_utf8(bytes).map_err(|_| format!("{}: the file is not UTF-8 text", full.display()))?;
                let parts: Vec<String> =
                    path.components().map(|c| c.as_os_str().to_string_lossy().into_owned()).collect();
                out.push(Source { path: parts.join("/"), text });
            }
        }
    }
    Ok(out)
}

/// Compiles a pack directory and reports its diagnostics, as `krc compile` and `krc check` both do.
fn compile_dir(dir: &str, options: &Options) -> Result<krc::Output, ExitCode> {
    let sources = match read_sources(Path::new(dir)) {
        Ok(s) => s,
        Err(message) => {
            eprintln!("{message}");
            return Err(ExitCode::from(REFUSED));
        }
    };
    let prefix = dir.trim_end_matches('/');
    let result = compile(&sources, options);
    let diagnostics = match &result {
        Ok(out) => &out.warnings,
        Err(diagnostics) => diagnostics,
    };
    for d in diagnostics {
        eprintln!("{prefix}/{d}");
    }
    result.map_err(|diagnostics| {
        let errors = diagnostics.iter().filter(|d| d.severity == krc::diag::Severity::Error).count();
        eprintln!(
            "krc: the pack was refused ({errors} error{}); nothing was written",
            if errors == 1 { "" } else { "s" }
        );
        ExitCode::from(REFUSED)
    })
}

fn run_check(args: &[String]) -> ExitCode {
    let mut runner: Option<String> = None;
    let mut dir: Option<&str> = None;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--runner" => {
                i += 1;
                match args.get(i) {
                    Some(r) => runner = Some(r.clone()),
                    None => return misuse("--runner needs a command"),
                }
            }
            other if other.starts_with('-') => return misuse(&format!("unknown option {other}")),
            other => {
                if dir.replace(other).is_some() {
                    return misuse("give one pack directory");
                }
            }
        }
        i += 1;
    }
    let Some(dir) = dir else {
        return misuse("check needs a pack directory");
    };
    // --runner wins over KRC_RUNNER (spec §12.3).
    let runner = runner.or_else(|| std::env::var("KRC_RUNNER").ok()).filter(|r| !r.trim().is_empty());
    let Some(runner) = runner else {
        eprintln!(
            "krc: no runner is configured, so nothing can judge the pack. Give --runner \"uv run \
             --project <kalends-rules-lang>/engine kalends-pack-check\" or set KRC_RUNNER"
        );
        return ExitCode::from(REFUSED);
    };
    let out = match compile_dir(dir, &Options::default()) {
        Ok(out) => out,
        Err(code) => return code,
    };
    // A fresh directory, so the runner reports the pack under its own name.
    let nonce = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_nanos()).unwrap_or(0);
    let temporary = std::env::temp_dir().join(format!("krc-check-{}-{nonce}", std::process::id()));
    let file = temporary.join(format!("{}.yaml", out.name));
    if let Err(e) = fs::create_dir(&temporary).and_then(|()| fs::write(&file, out.yaml.as_bytes())) {
        let _ = fs::remove_dir_all(&temporary);
        eprintln!("krc: cannot write the compiled pack to {}: {e}", file.display());
        return ExitCode::from(REFUSED);
    }
    let mut words = runner.split_whitespace();
    let program = words.next().unwrap_or_default();
    let status = std::process::Command::new(program).args(words).arg(&file).status();
    let _ = fs::remove_dir_all(&temporary);
    match status {
        Ok(s) => match s.code() {
            Some(0) => ExitCode::SUCCESS,
            Some(code) => ExitCode::from(u8::try_from(code).unwrap_or(REFUSED)),
            None => {
                eprintln!("krc: the runner was stopped before it finished");
                ExitCode::from(REFUSED)
            }
        },
        Err(e) => {
            eprintln!("krc: cannot run the runner `{program}`: {e}");
            ExitCode::from(REFUSED)
        }
    }
}

fn run_compile(args: &[String]) -> ExitCode {
    let mut check = false;
    let mut options = Options::default();
    let mut output: Option<&str> = None;
    let mut dir: Option<&str> = None;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--check" => check = true,
            "--allow-gaps" => options.allow_gaps = true,
            "-o" => {
                i += 1;
                match args.get(i) {
                    Some(o) => output = Some(o),
                    None => return misuse("-o needs a file name"),
                }
            }
            other if other.starts_with('-') => return misuse(&format!("unknown option {other}")),
            other => {
                if dir.replace(other).is_some() {
                    return misuse("give one pack directory");
                }
            }
        }
        i += 1;
    }
    let (Some(dir), Some(output)) = (dir, output) else {
        return misuse("compile needs a pack directory and -o <file>");
    };
    let yaml = match compile_dir(dir, &options) {
        Ok(out) => out.yaml,
        Err(code) => return code,
    };
    if check {
        return match fs::read(output) {
            Ok(existing) if existing == yaml.as_bytes() => ExitCode::SUCCESS,
            Ok(_) => {
                eprintln!("{output} is not what the sources compile to: run `krc compile {dir} -o {output}`");
                ExitCode::from(REFUSED)
            }
            Err(e) => {
                eprintln!("{output}: cannot read it to compare: {e}");
                ExitCode::from(REFUSED)
            }
        };
    }
    // Replace the file only once the whole pack has compiled (spec §12.1).
    if let Err(e) = write_atomically(output, &yaml) {
        eprintln!("{output}: cannot write the pack: {e}");
        return ExitCode::from(REFUSED);
    }
    ExitCode::SUCCESS
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        Some("--version") if args.len() == 1 => {
            println!("krc {}", env!("CARGO_PKG_VERSION"));
            ExitCode::SUCCESS
        }
        Some("--help") | None => {
            println!("{USAGE}");
            ExitCode::SUCCESS
        }
        Some("compile") => run_compile(&args[1..]),
        Some("fmt") => run_fmt(&args[1..]),
        Some("check") => run_check(&args[1..]),
        Some(other) => misuse(&format!("unknown command {other}")),
    }
}
