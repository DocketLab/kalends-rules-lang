# Editor support

Syntax colouring for `.krl` files, in VS Code (and editors that read its extensions, such as VSCodium) and in Vim or Neovim. Nothing is fetched from a marketplace: you install the files from this repository.

What is coloured, following the lexical rules of [`spec/language.md` §4](../spec/language.md#4-lexical-rules):

- **keywords** (`rule`, `on`, `from`, `due`, `citation`, …);
- **the legal choices** the language makes you write: the end-of-month convention (`clamp`, `overflow`, `end of month`), the criticality, the rolling direction, `calendar` or `working` days of a presumed receipt, and the closed sets of values (who is responsible, weekdays);
- the **id** of a rule and the **name** of a pack or calendar where it is declared or named;
- quoted text (with `\"` and `\\`, and any other backslash marked as an error), comments, dates, numbers and versions, the arrow `->` or `→`;
- a tab or a carriage return, which the compiler refuses, as an error.

Fact names (triggers, anchors, acts, attributes) are left plain.

## VS Code

Link the extension folder into your extensions and restart VS Code:

```
ln -s "$PWD/editors/vscode" ~/.vscode/extensions/docketlab.krl-0.1.0
```

(VSCodium: `~/.vscode-oss/extensions/`.) Or package it, with Node.js installed: `cd editors/vscode && npx @vscode/vsce package`, then *Extensions: Install from VSIX…*. Besides the colours, it makes `#` the comment character and sets `.krl` files to two-space indentation with spaces, UTF-8 and line feeds, as the language requires.

## Vim and Neovim

Link the folder as a package:

```
mkdir -p ~/.vim/pack/krl/start && ln -s "$PWD/editors/vim" ~/.vim/pack/krl/start/krl
# Neovim:
mkdir -p ~/.local/share/nvim/site/pack/krl/start && ln -s "$PWD/editors/vim" ~/.local/share/nvim/site/pack/krl/start/krl
```

`filetype plugin on` and `syntax on` must be set (they are by default in Neovim). Besides the colours, it sets two-space indentation with spaces and `#` comments.

## Keeping them up to date

A new keyword goes into both grammars: `cargo test` reads the keywords from the parser (`tests/editors.rs`) and fails until both colour it. The DocketLab website colours rules with its own copy of these lists (`layouts/_markup/render-codeblock-krl.html` in `DocketLab.github.io`): update it in the same change.
