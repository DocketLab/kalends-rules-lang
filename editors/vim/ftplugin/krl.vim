" Editing settings for the Kalends rules language (spec/language.md §4): indentation is made of
" spaces, in steps of two; a tab is refused; comments start with #.
if exists('b:did_ftplugin')
  finish
endif
let b:did_ftplugin = 1

setlocal expandtab shiftwidth=2 softtabstop=2
setlocal autoindent
setlocal comments=:# commentstring=#\ %s
setlocal formatoptions-=t
setlocal nobomb fileencoding=utf-8

let b:undo_ftplugin = 'setlocal expandtab< shiftwidth< softtabstop< autoindent< comments< commentstring< formatoptions< bomb< fileencoding<'
