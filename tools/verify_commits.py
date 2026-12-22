#!/usr/bin/env python3
"""Verify commit attribution against the contract in AGENTS.md.

Usage: python3 tools/verify_commits.py [<revision-range>]

The default range is origin/main..HEAD, i.e. the commits a branch adds.
Merge commits are skipped. Checks, per commit:
  1. A paragraph that looks like a trailer block but is not recognised by
     `git interpret-trailers --parse` (typically the blank line before it
     is missing) is reported.
  2. Every Co-Authored-By trailer has the form `Name <address>`, with a
     non-empty name and a well-formed address.
  3. No agent trailer is duplicated on one commit.

Exit status 0 when sound, 1 with a problem list otherwise.
"""
import re
import subprocess
import sys

CO_AUTHOR_RE = re.compile(r'^Co-Authored-By:\s*(?P<name>[^<>]+?)\s*<(?P<addr>[^<>@\s]+@[^<>@\s]+)>\s*$', re.I)


def git(*args, stdin=None):
    return subprocess.run(['git', *args], input=stdin, capture_output=True,
                          text=True, check=True).stdout


def main():
    rng = sys.argv[1] if len(sys.argv) > 1 else 'origin/main..HEAD'
    shas = git('rev-list', '--no-merges', rng).split()
    problems = []
    for sha in shas:
        body = git('log', '-1', '--format=%B', sha).rstrip('\n')
        parsed = git('interpret-trailers', '--parse', stdin=body + '\n').splitlines()
        parsed_co = [l for l in parsed if l.lower().startswith('co-authored-by:')]
        raw_co = [l for l in body.splitlines() if l.lower().startswith('co-authored-by:')]
        if len(raw_co) != len(parsed_co):
            problems.append(f'{sha[:7]}: Co-Authored-By line not in a trailer block '
                            f'(blank line before it is required)')
        for line in parsed_co:
            if not CO_AUTHOR_RE.match(line):
                problems.append(f'{sha[:7]}: malformed trailer: {line!r} '
                                f'(expected "Co-Authored-By: Name <address>")')
        if len(set(l.lower() for l in parsed_co)) != len(parsed_co):
            problems.append(f'{sha[:7]}: duplicate Co-Authored-By trailer')
    if problems:
        print('\n'.join(problems))
        return 1
    print(f'commit attribution OK: {len(shas)} commit(s) in {rng}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
