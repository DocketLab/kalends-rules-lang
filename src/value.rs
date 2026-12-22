//! The pack document, written two ways from one value: as YAML for people and Kalends (spec
//! §10.2), and as canonical JSON for the checksum (spec §10.4).

use std::fmt::Write as _;

use sha2::{Digest, Sha256};

use crate::date::Date;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Value {
    Str(String),
    Int(i64),
    Bool(bool),
    Date(Date),
    List(Vec<Item>),
    Map(Vec<(String, Value)>),
}

/// A list entry, with YAML comments that the loader discards and the checksum does not cover.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Item {
    pub value: Value,
    /// A comment line written before the entry.
    pub before: Option<String>,
    /// A comment written at the end of the entry's line, for a scalar.
    pub after: Option<String>,
}

impl Item {
    pub fn new(value: Value) -> Item {
        Item { value, before: None, after: None }
    }
}

pub fn s(text: impl Into<String>) -> Value {
    Value::Str(text.into())
}

pub fn list(values: impl IntoIterator<Item = Value>) -> Value {
    Value::List(values.into_iter().map(Item::new).collect())
}

pub fn map(entries: Vec<(&str, Value)>) -> Value {
    Value::Map(entries.into_iter().map(|(k, v)| (k.to_string(), v)).collect())
}

/// A string as JSON writes it with `ensure_ascii=False`, which YAML also reads in double quotes.
fn quoted(text: &str) -> String {
    let mut out = String::with_capacity(text.len() + 2);
    out.push('"');
    for c in text.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{8}' => out.push_str("\\b"),
            '\u{c}' => out.push_str("\\f"),
            c if (c as u32) < 0x20 => {
                let _ = write!(out, "\\u{:04x}", c as u32);
            }
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

fn scalar(value: &Value) -> Option<String> {
    match value {
        Value::Str(text) => Some(quoted(text)),
        Value::Int(n) => Some(n.to_string()),
        Value::Bool(b) => Some(b.to_string()),
        Value::Date(d) => Some(d.to_string()),
        Value::List(items) if items.is_empty() => Some("[]".into()),
        Value::Map(entries) if entries.is_empty() => Some("{}".into()),
        _ => None,
    }
}

fn comment(text: &str) -> String {
    // A comment ends at the line's end; a source text never holds a line break, but be sure.
    text.replace(['\n', '\r'], " ")
}

fn yaml_map(out: &mut String, entries: &[(String, Value)], indent: usize) {
    let pad = " ".repeat(indent);
    for (key, value) in entries {
        match scalar(value) {
            Some(text) => {
                let _ = writeln!(out, "{pad}{key}: {text}");
            }
            None => {
                let _ = writeln!(out, "{pad}{key}:");
                yaml_value(out, value, indent + 2);
            }
        }
    }
}

fn yaml_list(out: &mut String, items: &[Item], indent: usize) {
    let pad = " ".repeat(indent);
    for item in items {
        if let Some(before) = &item.before {
            let _ = writeln!(out, "{pad}# {}", comment(before));
        }
        match scalar(&item.value) {
            Some(text) => {
                let after = item.after.as_ref().map(|a| format!("  # {}", comment(a))).unwrap_or_default();
                let _ = writeln!(out, "{pad}- {text}{after}");
            }
            None => {
                // The nested block is written two spaces deeper, then its first line takes the dash.
                let mut nested = String::new();
                yaml_value(&mut nested, &item.value, indent + 2);
                let _ = write!(out, "{pad}- {}", &nested[indent + 2..]);
            }
        }
    }
}

fn yaml_value(out: &mut String, value: &Value, indent: usize) {
    match value {
        Value::Map(entries) => yaml_map(out, entries, indent),
        Value::List(items) => yaml_list(out, items, indent),
        other => {
            let _ = writeln!(out, "{}{}", " ".repeat(indent), scalar(other).unwrap_or_default());
        }
    }
}

/// The document as YAML, after a header of comment lines.
pub fn to_yaml(document: &Value, header: &[String]) -> String {
    let mut out = String::new();
    for line in header {
        let _ = writeln!(out, "# {}", comment(line));
    }
    yaml_value(&mut out, document, 0);
    out
}

/// Canonical JSON: keys sorted by code point, no white space, dates as ISO text (spec §10.4).
pub fn to_canonical_json(value: &Value) -> String {
    let mut out = String::new();
    json(&mut out, value);
    out
}

fn json(out: &mut String, value: &Value) {
    match value {
        Value::Str(text) => out.push_str(&quoted(text)),
        Value::Int(n) => out.push_str(&n.to_string()),
        Value::Bool(b) => out.push_str(if *b { "true" } else { "false" }),
        Value::Date(d) => out.push_str(&quoted(&d.to_string())),
        Value::List(items) => {
            out.push('[');
            for (i, item) in items.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                json(out, &item.value);
            }
            out.push(']');
        }
        Value::Map(entries) => {
            // Byte order of UTF-8 is code-point order, which is how Python sorts the keys.
            let mut sorted: Vec<&(String, Value)> = entries.iter().collect();
            sorted.sort_by(|a, b| a.0.cmp(&b.0));
            out.push('{');
            for (i, (key, value)) in sorted.into_iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                out.push_str(&quoted(key));
                out.push(':');
                json(out, value);
            }
            out.push('}');
        }
    }
}

/// The checksum of a pack document: SHA-256 of its canonical JSON without `manifest.checksum`
/// (Kalends §7.7.9).
pub fn checksum(document: &Value) -> String {
    let mut body = document.clone();
    if let Value::Map(sections) = &mut body
        && let Some((_, Value::Map(manifest))) = sections.iter_mut().find(|(k, _)| k == "manifest")
    {
        manifest.retain(|(k, _)| k != "checksum");
    }
    let digest = Sha256::digest(to_canonical_json(&body).as_bytes());
    let mut out = String::from("sha256:");
    for byte in digest {
        let _ = write!(out, "{byte:02x}");
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn writes_json_as_python_does() {
        // spec §10.4: sort_keys, compact separators, ensure_ascii=False
        let v = map(vec![
            ("b", list([s("é\"\\\n"), Value::Int(-3)])),
            ("a", map(vec![("z", Value::Bool(true)), ("y", Value::Date(Date::parse("2024-02-29").unwrap()))])),
            ("é", list([])),
            ("Z", s("\u{1}")),
        ]);
        assert_eq!(
            to_canonical_json(&v),
            r#"{"Z":"\u0001","a":{"y":"2024-02-29","z":true},"b":["é\"\\\n",-3],"é":[]}"#
        );
    }

    #[test]
    fn hashes_without_the_checksum_key() {
        // spec §10.4; the expected value is sha256 of `{"manifest":{"name":"x"}}`
        let with = map(vec![("manifest", map(vec![("name", s("x")), ("checksum", s("whatever"))]))]);
        let without = map(vec![("manifest", map(vec![("name", s("x"))]))]);
        assert_eq!(checksum(&with), checksum(&without));
        assert_eq!(
            checksum(&without),
            "sha256:688562ca05493cbf2de8f2869b32f84d9bc2f55352fc6f0e2f7e83dcb02cb4ce".to_string()
        );
    }

    #[test]
    fn writes_block_yaml() {
        // spec §10.2
        let mut holiday = Item::new(Value::Date(Date::parse("2024-01-01").unwrap()));
        holiday.after = Some("New Year".into());
        let mut rule = Item::new(map(vec![("id", s("a")), ("days", list([Value::Int(1)])), ("none", list([]))]));
        rule.before = Some("rules/a.krl:3".into());
        let v = map(vec![("rules", Value::List(vec![rule])), ("holidays", Value::List(vec![holiday]))]);
        assert_eq!(
            to_yaml(&v, &["header".into()]),
            "# header\nrules:\n  # rules/a.krl:3\n  - id: \"a\"\n    days:\n      - 1\n    none: []\nholidays:\n  - \
             2024-01-01  # New Year\n"
        );
    }
}
