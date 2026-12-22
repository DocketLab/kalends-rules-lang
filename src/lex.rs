//! Lexical rules (spec §4): turns a file into a tree of lines, each a list of tokens, nested by
//! indentation.

use std::rc::Rc;

use crate::diag::{Diags, Pos};

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum TokKind {
    Word(String),
    Str(String),
    Comma,
    Arrow,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Tok {
    pub kind: TokKind,
    pub col: usize,
}

impl Tok {
    /// How the token reads in an error message.
    pub fn describe(&self) -> String {
        match &self.kind {
            TokKind::Word(w) => format!("`{w}`"),
            TokKind::Str(_) => "a quoted text".to_string(),
            TokKind::Comma => "`,`".to_string(),
            TokKind::Arrow => "`->`".to_string(),
        }
    }
}

/// One significant line and the lines indented under it.
#[derive(Debug, Clone)]
pub struct Node {
    pub pos: Pos,
    pub toks: Vec<Tok>,
    /// For a `when` line, the expression as written, and the column it starts at (spec §8.10).
    pub tail: Option<(String, usize)>,
    pub children: Vec<Node>,
}

impl Node {
    pub fn first_word(&self) -> Option<&str> {
        match self.toks.first().map(|t| &t.kind) {
            Some(TokKind::Word(w)) => Some(w),
            _ => None,
        }
    }
}

fn forbidden(c: char) -> Option<&'static str> {
    match c {
        '\r' => Some("a carriage return: save the file with line feeds only (LF)"),
        '\t' => Some("a tab: indent and separate with spaces"),
        '\u{feff}' => Some("a byte-order mark: save the file as UTF-8 without one"),
        '\u{2028}' | '\u{2029}' => Some("a Unicode line or paragraph separator"),
        c if c.is_control() => Some("an invisible control character"),
        _ => None,
    }
}

/// The text after `when`, up to a comment, which starts at a `#` outside quotes. The expression
/// language quotes with `'` or `"` and has no escapes (Kalends §7.2.6).
fn expression_tail(chars: &[char]) -> String {
    let mut quote: Option<char> = None;
    let mut end = chars.len();
    for (i, &c) in chars.iter().enumerate() {
        match quote {
            Some(q) if c == q => quote = None,
            Some(_) => {}
            None if c == '\'' || c == '"' => quote = Some(c),
            None if c == '#' => {
                end = i;
                break;
            }
            None => {}
        }
    }
    chars[..end].iter().collect::<String>().trim().to_string()
}

pub(crate) type LineResult = Result<(Vec<Tok>, Option<(String, usize)>), (usize, String)>;

pub(crate) fn tokenize(chars: &[char], base: usize) -> LineResult {
    let starts_with_when =
        chars.len() >= 4 && chars[..4].iter().collect::<String>() == "when" && chars.get(4).is_none_or(|c| *c == ' ');
    if starts_with_when {
        let rest = &chars[4.min(chars.len())..];
        let lead = rest.iter().take_while(|c| **c == ' ').count();
        let tail = expression_tail(&rest[lead..]);
        let word = Tok { kind: TokKind::Word("when".into()), col: base };
        return Ok((vec![word], Some((tail, base + 4 + lead))));
    }
    let mut toks = Vec::new();
    let mut i = 0;
    while i < chars.len() {
        let c = chars[i];
        let col = base + i;
        match c {
            ' ' => i += 1,
            '#' => break,
            ',' => {
                toks.push(Tok { kind: TokKind::Comma, col });
                i += 1;
            }
            '→' => {
                toks.push(Tok { kind: TokKind::Arrow, col });
                i += 1;
            }
            '-' if chars.get(i + 1) == Some(&'>') => {
                toks.push(Tok { kind: TokKind::Arrow, col });
                i += 2;
            }
            '"' => {
                let mut text = String::new();
                i += 1;
                loop {
                    match chars.get(i) {
                        None => return Err((col, "this text has no closing `\"`".into())),
                        Some('"') => {
                            i += 1;
                            break;
                        }
                        Some('\\') => match chars.get(i + 1) {
                            Some(e @ ('"' | '\\')) => {
                                text.push(*e);
                                i += 2;
                            }
                            _ => {
                                return Err((
                                    base + i,
                                    "inside quotes, a backslash is written `\\\\` and a quote `\\\"`".into(),
                                ));
                            }
                        },
                        Some(&other) => {
                            text.push(other);
                            i += 1;
                        }
                    }
                }
                toks.push(Tok { kind: TokKind::Str(text), col });
            }
            _ => {
                let start = i;
                while i < chars.len() {
                    let c = chars[i];
                    if matches!(c, ' ' | ',' | '"' | '#' | '→') || (c == '-' && chars.get(i + 1) == Some(&'>')) {
                        break;
                    }
                    i += 1;
                }
                toks.push(Tok { kind: TokKind::Word(chars[start..i].iter().collect()), col });
            }
        }
    }
    Ok((toks, None))
}

/// Reads a file into its tree of lines. Errors are collected; a line in error is left out.
pub fn lex(file: &Rc<str>, text: &str, diags: &mut Diags) -> Vec<Node> {
    let mut flat: Vec<(usize, Node)> = Vec::new();
    for (index, line) in text.split('\n').enumerate() {
        let number = index + 1;
        let chars: Vec<char> = line.chars().collect();
        if let Some((col, why)) = chars.iter().enumerate().find_map(|(i, c)| forbidden(*c).map(|w| (i + 1, w))) {
            diags.error(&Pos::new(file, number, col), format!("this line holds {why}"));
            continue;
        }
        let indent = chars.iter().take_while(|c| **c == ' ').count();
        let rest = &chars[indent..];
        if rest.is_empty() || rest[0] == '#' {
            continue;
        }
        if indent % 2 != 0 {
            diags.error(
                &Pos::new(file, number, indent + 1),
                "indentation is made of steps of two spaces; this line is indented by an odd number",
            );
            continue;
        }
        match tokenize(rest, indent + 1) {
            Ok((toks, tail)) => {
                let pos = Pos::new(file, number, indent + 1);
                flat.push((indent / 2, Node { pos, toks, tail, children: Vec::new() }));
            }
            Err((col, why)) => diags.error(&Pos::new(file, number, col), why),
        }
    }
    let mut i = 0;
    build(&flat, &mut i, 0, diags)
}

fn build(flat: &[(usize, Node)], i: &mut usize, level: usize, diags: &mut Diags) -> Vec<Node> {
    let mut out = Vec::new();
    while let Some((line_level, node)) = flat.get(*i) {
        if *line_level < level {
            break;
        }
        *i += 1;
        if *line_level > level {
            diags.error(
                &node.pos,
                "this line is indented more than one step (two spaces) deeper than the line it belongs to",
            );
            continue;
        }
        let mut node = node.clone();
        node.children = build(flat, i, level + 1, diags);
        out.push(node);
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn run(text: &str) -> (Vec<Node>, Diags) {
        let file: Rc<str> = Rc::from("t.krl");
        let mut diags = Diags::default();
        let nodes = lex(&file, text, &mut diags);
        (nodes, diags)
    }

    fn words(node: &Node) -> Vec<String> {
        node.toks
            .iter()
            .map(|t| match &t.kind {
                TokKind::Word(w) => w.clone(),
                TokKind::Str(s) => format!("<{s}>"),
                TokKind::Comma => ",".into(),
                TokKind::Arrow => "->".into(),
            })
            .collect()
    }

    #[test]
    fn nests_by_indentation_and_drops_comments() {
        // spec §4: indentation, comments
        let (nodes, diags) =
            run("rule a.b \"T\" # title\n  due 4 months after, clamp\n\n  # note\n  version 1\nrule c\n");
        assert!(diags.list.is_empty(), "{diags:?}");
        assert_eq!(nodes.len(), 2);
        assert_eq!(words(&nodes[0]), ["rule", "a.b", "<T>"]);
        assert_eq!(words(&nodes[0].children[0]), ["due", "4", "months", "after", ",", "clamp"]);
        assert_eq!(nodes[0].children[1].pos.line, 5);
    }

    #[test]
    fn reads_both_arrows_and_escapes() {
        // spec §4 strings, §10.3 arrows
        let (nodes, diags) = run("2024-01-16->nominal \"a \\\"b\\\" \\\\\" → x\n");
        assert!(diags.list.is_empty(), "{diags:?}");
        assert_eq!(words(&nodes[0]), ["2024-01-16", "->", "nominal", "<a \"b\" \\>", "->", "x"]);
    }

    #[test]
    fn keeps_a_when_expression_as_written() {
        // spec §8.10: `when` is copied unchanged
        let (nodes, _) = run("when attributes.lang in ['fr', \"#x\"] and done.a  # why\n");
        assert_eq!(nodes[0].tail.as_ref().unwrap().0, "attributes.lang in ['fr', \"#x\"] and done.a");
    }

    #[test]
    fn refuses_what_cannot_be_seen_on_the_page() {
        // spec §4: tabs, carriage returns, separators, odd indentation, deep indentation
        for text in
            ["a\tb\n", "a\r\n", "a\u{2028}\n", "\u{feff}a\n", "a\n   b\n", "a\n    b\n", "\"open\n", "\"a\\n\"\n"]
        {
            let (_, diags) = run(text);
            assert!(diags.has_errors(), "{text:?} was accepted");
        }
    }
}
