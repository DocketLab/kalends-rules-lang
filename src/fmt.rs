//! `krc fmt`: one canonical layout for `.krl` files (spec §12.2). Formatting works line by line,
//! keeps every comment, and never changes what the compiler reads.

use std::rc::Rc;

use crate::diag::{Diagnostic, Diags};
use crate::lex::{self, Tok, TokKind};

/// Text clauses longer than this are re-wrapped (spec §12.2).
const WIDTH: usize = 100;

enum Line {
    Blank,
    Comment(String),
    Code { level: usize, toks: Vec<Tok>, tail: Option<String>, comment: Option<String> },
}

/// Where a comment starts on a line, if it has one: at a `#` outside a string. A `when` line quotes
/// with `'` or `"` and has no escapes; every other line quotes with `"` and escapes with `\`.
fn comment_start(chars: &[char], is_when: bool) -> Option<usize> {
    let mut quote: Option<char> = None;
    let mut i = 0;
    while i < chars.len() {
        let c = chars[i];
        match quote {
            Some(_) if c == '\\' && !is_when => i += 1,
            Some(q) if c == q => quote = None,
            Some(_) => {}
            None if c == '"' || (is_when && c == '\'') => quote = Some(c),
            None if c == '#' => return Some(i),
            None => {}
        }
        i += 1;
    }
    None
}

fn quote(text: &str) -> String {
    format!("\"{}\"", text.replace('\\', "\\\\").replace('"', "\\\""))
}

fn render(toks: &[Tok], tail: &Option<String>) -> String {
    if let Some(expression) = tail {
        return if expression.is_empty() { "when".into() } else { format!("when {expression}") };
    }
    let mut out = String::new();
    for tok in toks {
        if matches!(tok.kind, TokKind::Comma) {
            out.push(',');
            continue;
        }
        if !out.is_empty() {
            out.push(' ');
        }
        match &tok.kind {
            TokKind::Word(w) => out.push_str(w),
            TokKind::Str(s) => out.push_str(&quote(s)),
            TokKind::Arrow => out.push_str("->"),
            TokKind::Comma => {}
        }
    }
    out
}

fn read_lines(text: &str) -> Vec<Line> {
    let mut out = Vec::new();
    for raw in text.split('\n') {
        let chars: Vec<char> = raw.chars().collect();
        let indent = chars.iter().take_while(|c| **c == ' ').count();
        let rest = &chars[indent..];
        if rest.iter().all(|c| *c == ' ') {
            out.push(Line::Blank);
            continue;
        }
        if rest[0] == '#' {
            out.push(Line::Comment(rest[1..].iter().collect::<String>().trim_end().to_string()));
            continue;
        }
        let is_when =
            rest.len() >= 4 && rest[..4].iter().collect::<String>() == "when" && rest.get(4).is_none_or(|c| *c == ' ');
        let comment =
            comment_start(rest, is_when).map(|at| rest[at + 1..].iter().collect::<String>().trim_end().to_string());
        // The file has passed the lexer already, so the line tokenizes.
        let (toks, tail) = lex::tokenize(rest, indent + 1).unwrap_or_default();
        out.push(Line::Code { level: indent / 2, toks, tail: tail.map(|(t, _)| t), comment });
    }
    out
}

fn text_head(toks: &[Tok]) -> Option<(&str, &str)> {
    match toks {
        [Tok { kind: TokKind::Word(w), .. }, Tok { kind: TokKind::Str(s), .. }]
            if matches!(w.as_str(), "citation" | "verification" | "note") =>
        {
            Some((w, s))
        }
        _ => None,
    }
}

fn lone_string(toks: &[Tok]) -> Option<&str> {
    match toks {
        [Tok { kind: TokKind::Str(s), .. }] => Some(s),
        _ => None,
    }
}

/// A text split at single spaces into lines of at most `WIDTH` characters where it can be;
/// joining the parts with one space gives the text back. `None` if a part would be blank, which
/// the parser refuses.
fn wrap(indent: usize, keyword: &str, text: &str) -> Option<Vec<String>> {
    let pad = " ".repeat(indent);
    let mut parts: Vec<String> = Vec::new();
    let mut current: Option<String> = None;
    for piece in text.split(' ') {
        let head = parts.is_empty();
        let room =
            if head { WIDTH.saturating_sub(indent + keyword.len() + 1) } else { WIDTH.saturating_sub(indent + 2) };
        current = Some(match current {
            None => piece.to_string(),
            Some(c) if quote(&format!("{c} {piece}")).chars().count() <= room => format!("{c} {piece}"),
            Some(c) => {
                parts.push(c);
                piece.to_string()
            }
        });
    }
    parts.extend(current);
    if parts.iter().any(|p| p.trim().is_empty()) {
        return None;
    }
    let mut lines = vec![format!("{pad}{keyword} {}", quote(&parts[0]))];
    lines.extend(parts[1..].iter().map(|p| format!("{pad}  {}", quote(p))));
    Some(lines)
}

/// The canonical layout of a file, or the lexical errors that keep it from being formatted.
pub fn format(file: &Rc<str>, text: &str) -> Result<String, Vec<Diagnostic>> {
    let mut diags = Diags::default();
    lex::lex(file, text, &mut diags);
    if diags.has_errors() {
        return Err(diags.list);
    }
    let lines = read_lines(text);
    let next_level = |from: usize| {
        lines[from..]
            .iter()
            .find_map(|l| match l {
                Line::Code { level, .. } => Some(*level),
                _ => None,
            })
            .unwrap_or(0)
    };
    let mut out: Vec<String> = Vec::new();
    let mut blank = false;
    let mut after_comment = false;
    let mut i = 0;
    while i < lines.len() {
        match &lines[i] {
            Line::Blank => {
                blank = true;
                after_comment = false;
                i += 1;
            }
            Line::Comment(text) => {
                let level = next_level(i);
                if level == 0 && !after_comment {
                    blank = true;
                }
                if blank && !out.is_empty() {
                    out.push(String::new());
                }
                blank = false;
                out.push(format!("{}#{text}", " ".repeat(level * 2)));
                after_comment = true;
                i += 1;
            }
            Line::Code { level, toks, tail, comment } => {
                if *level == 0 && !after_comment {
                    blank = true;
                }
                if blank && !out.is_empty() && !after_comment {
                    out.push(String::new());
                }
                blank = false;
                after_comment = false;
                let pad = " ".repeat(level * 2);
                // A text clause and its continuations, re-wrapped when no comment sits among them.
                if let (Some((keyword, first)), None) = (text_head(toks), comment) {
                    let mut text = first.to_string();
                    let mut j = i + 1;
                    while let Some(Line::Code { level: l, toks: t, comment: None, .. }) = lines.get(j)
                        && *l == level + 1
                        && let Some(more) = lone_string(t)
                    {
                        text.push(' ');
                        text.push_str(more);
                        j += 1;
                    }
                    if let Some(wrapped) = wrap(level * 2, keyword, &text) {
                        out.extend(wrapped);
                        i = j;
                        continue;
                    }
                }
                let code = render(toks, tail);
                out.push(match comment {
                    Some(c) => format!("{pad}{code}  #{c}"),
                    None => format!("{pad}{code}"),
                });
                i += 1;
            }
        }
    }
    let mut text = out.join("\n");
    if !text.is_empty() {
        text.push('\n');
    }
    Ok(text)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fmt(text: &str) -> String {
        format(&Rc::from("t.krl"), text).unwrap()
    }

    #[test]
    fn lays_out_spacing_comments_and_blank_lines() {
        // spec §12.2
        let messy = "\n\n# Lead comment\ndefaults\n  profiles   A ,B   \n# about the rule\nrule a.b  \"T\"   # \
                     trailing\n\n\n  due 1 month after ,clamp\n  version 1 effective 2010-01-01\n    examples\n      \
                     2024-01-31→nominal 2024-02-29,due 2024-02-29\n\n\n";
        let tidy = "# Lead comment\ndefaults\n  profiles A, B\n\n# about the rule\nrule a.b \"T\"  # trailing\n\n  due \
                    1 month after, clamp\n  version 1 effective 2010-01-01\n    examples\n      2024-01-31 -> nominal \
                    2024-02-29, due 2024-02-29\n";
        assert_eq!(fmt(messy), tidy);
        assert_eq!(fmt(tidy), tidy);
    }

    #[test]
    fn keeps_when_expressions_and_escapes() {
        // spec §12.2: `when` as written; §4 escapes
        let text = "rule a\n  when attributes.x   in ['a',  \"#\"]  # why\n  citation \"say \\\"hi\\\" \\\\ there\"\n";
        assert_eq!(fmt(text), text);
    }

    #[test]
    fn rewraps_long_texts_without_changing_them() {
        // spec §12.2: split only at spaces, joined text unchanged
        let long = "word ".repeat(40).trim_end().to_string();
        let text = format!("rule a\n  citation \"{long}\"\n");
        let out = fmt(&text);
        assert!(out.lines().all(|l| l.chars().count() <= WIDTH), "{out}");
        assert!(out.lines().count() > 2);
        let joined: Vec<String> = out
            .lines()
            .skip(1)
            .map(|l| l.trim().trim_start_matches("citation ").trim_matches('"').to_string())
            .collect();
        assert_eq!(joined.join(" "), long);
        assert_eq!(fmt(&out), out);
        // Short continuations are joined back into one line.
        assert_eq!(fmt("rule a\n  note \"a b\"\n    \"c\"\n"), "rule a\n  note \"a b c\"\n");
        // A text with a comment among its lines is left as written.
        let commented = "rule a\n  note \"a\"\n    \"b\"  # keep\n";
        assert_eq!(fmt(commented), commented);
    }

    #[test]
    fn leaves_a_file_it_cannot_read() {
        // spec §12.2
        assert!(format(&Rc::from("t.krl"), "rule a\n\tdue\n").is_err());
    }
}
