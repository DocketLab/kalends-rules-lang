//! The editor grammars in `editors/` colour every keyword the parser reads (spec §4: keywords are
//! fixed). The keywords are taken from the parser's source, so a new keyword fails this test until
//! the grammars know it.

use std::collections::BTreeSet;
use std::fs;

/// The words of the parser that are keywords: the text of a string literal that is the argument of
/// `keyword(…)`, `eat(…)` or `first_word() == Some(…)`, the first of a `("word", "value")` pair (`one_of`, the units), or a
/// match arm (`"word" =>`, `"word" |`).
fn parser_keywords() -> BTreeSet<String> {
    let mut words = BTreeSet::new();
    for file in ["src/parse.rs", "src/lex.rs"] {
        let src = fs::read_to_string(file).unwrap();
        let mut rest = src.as_str();
        while let Some(start) = rest.find('"') {
            let before = rest[..start].trim_end();
            let after_open = &rest[start + 1..];
            let Some(len) = after_open.find('"') else { break };
            let text = &after_open[..len];
            let after = &after_open[len + 1..];
            rest = after;
            if text.is_empty() || !text.chars().all(|c| c.is_ascii_lowercase() || c == '_' || c == ' ') {
                continue;
            }
            let argument = ["keyword(", "eat(", "== Some("].iter().any(|call| before.ends_with(call));
            let tuple =
                before.strip_suffix('(').is_some_and(|b| b.ends_with(['[', ',']) || b.ends_with(char::is_whitespace));
            let pair = tuple && after.starts_with(", \"");
            let arm = after.trim_start().starts_with("=>") || after.trim_start().starts_with('|');
            if argument || pair || arm {
                words.extend(text.split(' ').map(str::to_string));
            }
        }
    }
    words
}

/// Whether `word` is in `grammar` as a whole word, letters, digits and `_` not continuing it.
fn names(grammar: &str, word: &str) -> bool {
    let is_word = |c: char| c.is_ascii_alphanumeric() || c == '_';
    grammar.match_indices(word).any(|(i, _)| {
        !grammar[..i].chars().next_back().is_some_and(is_word)
            && !grammar[i + word.len()..].chars().next().is_some_and(is_word)
    })
}

#[test]
fn the_parser_keywords_are_found() {
    let words = parser_keywords();
    for word in ["rule", "due", "whichever", "clamp", "end", "month", "team", "member", "when", "skipped"] {
        assert!(words.contains(word), "`{word}` not found in the parser: {words:?}");
    }
    for word in words.iter() {
        assert!(!word.contains(' ') && !word.is_empty(), "not a word: {word:?}");
    }
}

#[test]
fn the_editor_grammars_colour_every_keyword() {
    let words = parser_keywords();
    for grammar in ["editors/vscode/syntaxes/krl.tmLanguage.json", "editors/vim/syntax/krl.vim"] {
        let text = fs::read_to_string(grammar).unwrap();
        let missing: Vec<&String> = words.iter().filter(|w| !names(&text, w)).collect();
        assert!(missing.is_empty(), "{grammar} does not colour {missing:?}");
    }
}
