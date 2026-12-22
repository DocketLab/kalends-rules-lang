" Vim syntax file
" Language:    Kalends rules language (.krl)
" Maintainer:  DocketLab, https://github.com/DocketLab/kalends-rules-lang
" License:     MIT
"
" Follows the lexical rules of spec/language.md §4. Keep the word lists in step with the parser
" (src/parse.rs): tests/editors.rs checks that every keyword it reads is here.

if exists('b:current_syntax')
  finish
endif

let s:cpo_save = &cpo
set cpo&vim

syntax case match
" Ids, names and fact names hold letters, digits, _, - and .: a keyword inside one is not a keyword.
syntax iskeyword @,48-57,_,-,.

" Words the parser reads. "end", "of", "team" and "member" are only read in "end of month" and
" "team member", matched below as choices; "calendar" is matched below too, since it is also a
" way of counting days.
syntax keyword krlKeyword after and author before changelog citation closed closes closures
syntax keyword krlKeyword completed criticality date day days defaults depends done due effective
syntax keyword krlKeyword examples extendable format from given holidays if is jurisdictions later
syntax keyword krlKeyword licence month months no nominal not note on only open opens or pack
syntax keyword krlKeyword presumed profiles published receipt remind reminders responsible roll
syntax keyword krlKeyword rule skipped starts to unless until verification version weekend when
syntax keyword krlKeyword whichever year years
syntax match   krlKeyword /\<calendar\>/

" The legal choices the language makes explicit, and the closed sets of values.
syntax keyword krlChoice clamp overflow fatal important routine forward backward attorney paralegal
syntax keyword krlChoice monday tuesday wednesday thursday friday saturday sunday
syntax match   krlChoice /\<end\s\+of\s\+month\>/
syntax match   krlChoice /\<team\s\+member\>/
syntax match   krlChoice /\<\%(calendar\|working\)\ze\s\+days\=\>/

" The id of a rule, the name of a pack or of a calendar, where they are declared or named.
syntax match   krlName /\%(\<\%(rule\|pack\|calendar\|depends\s\+on\)\s\+\)\@<=\%(days\=\>\)\@![A-Za-z0-9][A-Za-z0-9_.-]*/

syntax match   krlNumber /\<\d\+\%(\.\d\+\)*\>/
syntax match   krlDate /\<\d\{4}-\d\d-\d\d\>/
syntax match   krlArrow /->\|→/

syntax region  krlString start=/"/ skip=/\\[\\"]/ end=/"\|$/ oneline contains=krlEscape,krlBadEscape
syntax match   krlBadEscape /\\./ contained
syntax match   krlEscape /\\[\\"]/ contained
syntax match   krlComment /#.*$/ contains=@Spell

" Refused anywhere in a file: a tab, a carriage return.
syntax match   krlRefused /[\t\r]/

highlight default link krlKeyword   Keyword
highlight default link krlChoice    Special
highlight default link krlName      Function
highlight default link krlNumber    Number
highlight default link krlDate      Number
highlight default link krlArrow     Operator
highlight default link krlString    String
highlight default link krlEscape    SpecialChar
highlight default link krlBadEscape Error
highlight default link krlComment   Comment
highlight default link krlRefused   Error

let b:current_syntax = 'krl'

let &cpo = s:cpo_save
unlet s:cpo_save
