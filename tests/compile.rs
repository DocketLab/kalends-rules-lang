//! The compiler end to end. The golden packs in `tests/golden/` were checked with the engine
//! (`krc check` with `kalends-pack-check`): the checksum reads verified, every rule builds,
//! every fixture passes and coverage has no gap.

use std::fs;
use std::path::Path;

use krc::diag::Severity;
use krc::{Options, Source, compile};

fn read_dir(dir: &Path, prefix: &str, out: &mut Vec<Source>) {
    for entry in fs::read_dir(dir).unwrap() {
        let path = entry.unwrap().path();
        let name = path.file_name().unwrap().to_string_lossy().into_owned();
        let relative = if prefix.is_empty() { name } else { format!("{prefix}/{name}") };
        if path.is_dir() {
            read_dir(&path, &relative, out);
        } else if relative.ends_with(".krl") {
            out.push(Source { path: relative, text: fs::read_to_string(&path).unwrap() });
        }
    }
}

fn sources(dir: &str) -> Vec<Source> {
    let mut out = Vec::new();
    read_dir(&Path::new(env!("CARGO_MANIFEST_DIR")).join(dir), "", &mut out);
    out
}

fn golden(name: &str) -> String {
    let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/golden").join(name);
    fs::read_to_string(path).unwrap().replace("krc VERSION", &format!("krc {}", env!("CARGO_PKG_VERSION")))
}

fn compiled(sources: &[Source]) -> String {
    match compile(sources, &Options::default()) {
        Ok(out) => {
            assert!(out.warnings.is_empty(), "{:?}", out.warnings);
            out.yaml
        }
        Err(errors) => panic!("refused: {}", errors.iter().map(|e| e.to_string()).collect::<Vec<_>>().join("\n")),
    }
}

#[test]
fn compiles_the_sample_pack_as_kalends_verified_it() {
    // spec §10.2, §10.4
    assert_eq!(compiled(&sources("samples/xx-example")), golden("xx-example.yaml"));
}

#[test]
fn compiles_every_construct_as_kalends_verified_it() {
    // spec §8 (every clause), §9 (versions replace clauses), §10.3 (examples)
    assert_eq!(compiled(&sources("tests/packs/features")), golden("xx-features.yaml"));
}

#[test]
fn output_does_not_depend_on_where_blocks_are() {
    // spec §2 principle 7, §3, §10.2
    let mut moved = sources("samples/xx-example");
    moved.reverse();
    for s in &mut moved {
        s.path = s.path.replace("rules/", "elsewhere/").replace("calendars/", "z/");
    }
    let strip = |yaml: String| yaml.lines().filter(|l| !l.trim_start().starts_with('#')).collect::<Vec<_>>().join("\n");
    assert_eq!(strip(compiled(&moved)), strip(golden("xx-example.yaml")));
}

// --- refusals ------------------------------------------------------------------------------------

const PACK: &str = "pack t\n  version 1\n  format 1\n  jurisdictions XX\n  author \"A\"\n  licence CC-BY-4.0\n  \
                    published 2026-01-01\n  changelog\n    1 \"First\"\n";

const CALENDAR: &str = "calendar EXAMPLE\n  weekend saturday, sunday\n  no holidays\n  no closures\n";

/// A rule that compiles, with full coverage, to be varied by each test.
const RULE: &str = "\
defaults
  profiles XX
  calendar EXAMPLE
  roll forward
  responsible attorney
  remind 7 days before

rule t.r \"Title\"
  on mailed from notified
  due 1 month after, clamp
  criticality fatal
  extendable
  citation \"Rule 1\"
  verification \"Fictional.\"
  version 1 effective 2010-01-01
    examples
      2024-01-29 -> nominal 2024-02-29, due 2024-02-29
      2024-01-31 -> nominal 2024-02-29, due 2024-02-29
      2024-05-31 -> nominal 2024-06-30, due 2024-07-01
";

fn run(rules: &str, options: &Options) -> Result<Vec<String>, Vec<String>> {
    let files = vec![
        Source { path: "pack.krl".into(), text: PACK.into() },
        Source { path: "calendar.krl".into(), text: CALENDAR.into() },
        Source { path: "rules.krl".into(), text: rules.into() },
    ];
    let show = |list: Vec<krc::diag::Diagnostic>| list.into_iter().map(|d| d.to_string()).collect::<Vec<_>>();
    match compile(&files, options) {
        Ok(out) => Ok(show(out.warnings)),
        Err(errors) => Err(show(errors)),
    }
}

/// Asserts that the rules are refused with an error that contains `needle`.
fn refused(rules: &str, needle: &str) {
    match run(rules, &Options::default()) {
        Ok(_) => panic!("accepted, expected an error containing {needle:?}"),
        Err(errors) => assert!(
            errors.iter().any(|e| e.contains("error") && e.contains(needle)),
            "no error contains {needle:?}:\n{}",
            errors.join("\n")
        ),
    }
}

fn replace(from: &str, to: &str) -> String {
    assert!(RULE.contains(from), "{from:?}");
    RULE.replacen(from, to, 1)
}

#[test]
fn the_base_rule_compiles() {
    assert_eq!(run(RULE, &Options::default()), Ok(vec![]));
}

#[test]
fn refuses_a_month_period_without_a_convention() {
    // spec §8.3, D-4
    refused(&replace("1 month after, clamp", "1 month after"), "needs an end-of-month convention");
}

#[test]
fn refuses_a_convention_on_days() {
    // spec §8.3
    refused(&replace("1 month after, clamp", "30 days after, clamp"), "takes no end-of-month convention");
}

#[test]
fn refuses_a_legal_choice_in_defaults() {
    // spec §7, D-4
    let text = replace("  remind 7 days before\n", "  remind 7 days before\n  criticality fatal\n");
    refused(&text, "cannot be a default: it is a legal choice");
    refused(
        &replace("  remind 7 days before\n", "  remind 7 days before\n  due 1 month after, clamp\n"),
        "cannot be a default",
    );
}

#[test]
fn refuses_a_rule_without_its_citation_or_verification() {
    // spec §8.1, principle 3
    refused(&replace("  citation \"Rule 1\"\n", ""), "has no `citation` clause");
    refused(&replace("  verification \"Fictional.\"\n", ""), "has no `verification` clause");
    refused(&replace("  criticality fatal\n", ""), "has no `criticality` clause");
    refused(&replace("  extendable\n", ""), "has no `extendable (or not extendable)` clause");
}

#[test]
fn refuses_alternatives_without_whichever_is_later() {
    // spec §8.5
    let alt = "  due 1 month after, clamp\n    or 1 month after other_date, clamp\n";
    refused(&replace("  due 1 month after, clamp\n", alt), "must end with the line `whichever is later`");
    let only_later = "  due 1 month after, clamp\n    whichever is later\n";
    refused(&replace("  due 1 month after, clamp\n", only_later), "needs at least one `or");
    let same = "  due 1 month after, clamp\n    or 2 months after notified, clamp\n    whichever is later\n";
    refused(&replace("  due 1 month after, clamp\n", same), "must count from different dates");
}

#[test]
fn refuses_a_clause_stated_twice() {
    // spec §8.1
    refused(&replace("  extendable\n", "  extendable\n  not extendable\n"), "is already stated in this block");
}

#[test]
fn refuses_versions_out_of_order() {
    // spec §9
    let v2 = format!("{RULE}  version 3 effective 2020-01-01\n");
    refused(&v2, "expected version 2 here");
    let earlier = format!("{RULE}  version 2 effective 2009-01-01\n");
    refused(&earlier, "effective dates must increase");
}

#[test]
fn a_version_replaces_a_clause_as_a_whole() {
    // spec §9: the version's `due` replaces the rule's, convention included
    let v2 = format!(
        "{RULE}  version 2 effective 2020-01-01\n    due 10 days after\n    examples\n      2024-02-19 -> nominal \
         2024-02-29, due 2024-02-29\n      2024-02-20 -> nominal 2024-03-01, due 2024-03-01\n      2024-02-23 -> \
         nominal 2024-03-04, due 2024-03-04\n      2024-02-24 -> nominal 2024-03-05, due 2024-03-05\n      \
         2024-02-14 -> nominal 2024-02-24, due 2024-02-26\n"
    );
    assert_eq!(run(&v2, &Options::default()), Ok(vec![]));
    let bare = format!("{RULE}  version 2 effective 2020-01-01\n    due 2 months after\n");
    refused(&bare, "needs an end-of-month convention");
}

#[test]
fn refuses_examples_of_the_wrong_kind() {
    // spec §10.3
    refused(
        &format!("{RULE}      2024-03-01 -> opens 2024-03-01\n"),
        "its examples state `nominal <date>, due <date>`",
    );
}

#[test]
fn coverage_gaps_are_errors_unless_allowed() {
    // spec §11, coverage
    let no_roll = replace("      2024-05-31 -> nominal 2024-06-30, due 2024-07-01\n", "");
    refused(&no_roll, "whose due date differs from its nominal date");
    let allowed = run(&no_roll, &Options { allow_gaps: true }).expect("a gap is a warning with --allow-gaps");
    assert!(allowed.iter().any(|w| w.contains("warning") && w.contains("whose due date differs")), "{allowed:?}");
    let no_month_end = replace("      2024-01-31 -> nominal 2024-02-29, due 2024-02-29\n", "").replace(
        "2024-05-31 -> nominal 2024-06-30, due 2024-07-01",
        "2024-05-30 -> nominal 2024-06-30, due 2024-07-01",
    );
    refused(&no_month_end, "whose anchor is the last day of its month");
    let skipped_only = "    examples\n      2024-02-29 given done x -> skipped\n";
    let text = replace(
        "    examples\n      2024-01-29 -> nominal 2024-02-29, due 2024-02-29\n      2024-01-31 -> nominal 2024-02-29, \
         due 2024-02-29\n      2024-05-31 -> nominal 2024-06-30, due 2024-07-01\n",
        skipped_only,
    )
    .replace("  extendable\n", "  extendable\n  receipt presumed 5 calendar days later\n  unless done x\n");
    refused(&text, "that is not skipped, so that the presumed receipt is computed");
    // A skipped example on 29 February covers neither the leap day nor the month end.
    refused(&text, "that is not skipped and states 29 February");
    refused(&text, "that is not skipped and whose anchor is the last day of its month");
}

#[test]
fn checks_windows() {
    // spec §8.6
    refused(&replace("  due 1 month after, clamp\n", "  opens 1 month after, clamp\n"), "must say how it closes");
    refused(&replace("  extendable\n", "  extendable\n  closes on granted\n"), "belong to a window");
    let event_is_anchor =
        replace("  due 1 month after, clamp\n", "  opens 1 month after, clamp\n  closes on notified\n");
    refused(&event_is_anchor, "cannot be one of its anchors");
}

#[test]
fn checks_the_rules_and_calendars_a_closed_pack_names() {
    // spec §11, Kalends §7.2.5
    refused(&replace("  calendar EXAMPLE\n", "  calendar OTHER\n"), "calendar OTHER is not in the pack");
    refused(
        &replace("  extendable\n", "  extendable\n  starts when t.nothing is completed\n"),
        "rule t.nothing is not in the pack",
    );
    refused(
        &replace("  extendable\n", "  extendable\n  starts when t.r is completed\n"),
        "cannot start when it is itself completed",
    );
    let cycle = format!(
        "{}\n{}",
        replace("  extendable\n", "  extendable\n  starts when t.s is completed\n"),
        RULE.split_once("rule t.r").unwrap().1.replacen(" \"Title\"", "rule t.s", 1).replacen(
            "  extendable\n",
            "  extendable\n  starts when t.r is completed\n",
            1
        )
    )
    .replace("\nrule t.s\n", "\nrule t.s\n");
    refused(&cycle, "start after each other in a circle: t.r → t.s → t.r");
}

#[test]
fn reports_errors_where_they_are_and_says_what_to_write() {
    // spec §11: file, line and column, and every error, not only the first
    let errors = run(&replace("  criticality fatal\n", "  criticality severe\n"), &Options::default()).unwrap_err();
    assert!(
        errors
            .iter()
            .any(|e| e.starts_with("rules.krl:11:15: error: expected a criticality: `fatal`, `important`, `routine`")),
        "{errors:?}"
    );
    // A clause that cannot be read is not also reported as missing.
    assert!(!errors.iter().any(|e| e.contains("has no `criticality` clause")), "{errors:?}");
    let two = replace("  criticality fatal\n", "  criticality severe\n").replace("  extendable\n", "  extendible\n");
    assert!(run(&two, &Options::default()).unwrap_err().len() >= 2);
}

#[test]
fn refuses_a_pack_it_cannot_write() {
    // spec §5, §10.1
    let files = vec![Source { path: "rules.krl".into(), text: RULE.into() }];
    let errors = compile(&files, &Options::default()).err().unwrap();
    assert!(errors.iter().any(|e| e.to_string().contains("has no pack.krl")));
    let format2 = vec![
        Source { path: "pack.krl".into(), text: PACK.replace("format 1", "format 2") },
        Source { path: "calendar.krl".into(), text: CALENDAR.into() },
        Source { path: "rules.krl".into(), text: RULE.into() },
    ];
    let errors = compile(&format2, &Options::default()).err().unwrap();
    assert!(errors.iter().any(|e| e.severity == Severity::Error && e.message.contains("writes pack format 1")));
}

#[test]
fn refuses_calendars_that_are_not_fully_stated() {
    // spec §6
    let files = |calendar: &str| {
        vec![
            Source { path: "pack.krl".into(), text: PACK.into() },
            Source { path: "calendar.krl".into(), text: calendar.into() },
            Source { path: "rules.krl".into(), text: RULE.into() },
        ]
    };
    let message = |calendar: &str| {
        compile(&files(calendar), &Options::default()).err().unwrap().iter().map(|e| e.to_string()).collect::<String>()
    };
    assert!(message(&CALENDAR.replace("  no closures\n", "")).contains("does not state its closures"));
    let twice = CALENDAR.replace("  no holidays\n", "  holidays\n    2024-01-01\n    2023-12-31 to 2024-01-02\n");
    assert!(message(&twice).contains("2024-01-01 is already a holiday"));
    let long = CALENDAR.replace("  no holidays\n", "  holidays\n    2024-01-01 to 2025-12-31\n");
    assert!(message(&long).contains("at most 366 days"));
    let closure = CALENDAR.replace("  no closures\n", "  closures\n    2024-01-02 to 2024-01-03\n");
    assert!(message(&closure).contains("the reason for the closure"));
}

// --- fmt (spec §12.2) ----------------------------------------------------------------------------

#[test]
fn formatting_changes_nothing_the_compiler_reads() {
    // spec §12.2: same pack before and after, apart from source line numbers in YAML comments
    let strip = |yaml: String| yaml.lines().filter(|l| !l.trim_start().starts_with('#')).collect::<Vec<_>>().join("\n");
    for dir in ["samples/xx-example", "tests/packs/features"] {
        let original = sources(dir);
        let formatted: Vec<Source> = original
            .iter()
            .map(|s| Source { path: s.path.clone(), text: krc::fmt::format(&s.path.as_str().into(), &s.text).unwrap() })
            .collect();
        for s in &formatted {
            let again = krc::fmt::format(&s.path.as_str().into(), &s.text).unwrap();
            assert_eq!(again, s.text, "{dir}/{}: formatting twice changes the file", s.path);
        }
        assert_eq!(strip(compiled(&formatted)), strip(compiled(&original)), "{dir}");
    }
}

#[test]
fn the_repository_s_own_sources_are_formatted() {
    // spec §12.2; CI runs `krc fmt --check` on the same files. tests/packs/features is left out on
    // purpose: it holds non-canonical forms for the compiler to read.
    for dir in ["samples/xx-example"] {
        for s in sources(dir) {
            let formatted = krc::fmt::format(&s.path.as_str().into(), &s.text).unwrap();
            assert_eq!(formatted, s.text, "{dir}/{} is not in the canonical layout: run `krc fmt`", s.path);
        }
    }
}
