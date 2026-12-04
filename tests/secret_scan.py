#!/usr/bin/env python3
"""Dependency-free secret scan over all tracked files (and optionally history).

Looks for well-known credential shapes: cloud/API keys, tokens, private keys.
It is deliberately conservative and local only (no network). Exit 1 on a hit.

    python3 tests/secret_scan.py            # tracked files
    python3 tests/secret_scan.py --history  # also every historical blob
"""
import re
import subprocess
import sys

# Patterns are assembled from pieces so that this file does not match itself.
PATTERNS = {
    'private key block': re.compile('-----BEGIN ' + r'(?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY'),
    'AWS access key id': re.compile(r'\b(?:AKIA|ASIA)[0-9A-Z]{16}\b'),
    'GitHub token': re.compile(r'\bgh[pousr]_[A-Za-z0-9]{36,}\b'),
    'GitHub fine-grained token': re.compile(r'\bgithub_pat_[A-Za-z0-9_]{50,}\b'),
    'Slack token': re.compile(r'\bxox[baprs]-[A-Za-z0-9-]{10,}\b'),
    'Anthropic/OpenAI style key': re.compile(r'\bsk-(?:ant-)?[A-Za-z0-9_-]{32,}\b'),
    'Google API key': re.compile(r'\bAIza[0-9A-Za-z_-]{35}\b'),
    'generic secret assignment': re.compile(
        r'(?i)\b(?:password|passwd|secret|api[_-]?key|token)\b\s*[:=]\s*["\'][A-Za-z0-9/+_=-]{16,}["\']'),
}


def git(*args):
    return subprocess.run(['git'] + list(args), capture_output=True, check=True).stdout


def scan_text(label, text, hits):
    for lineno, line in enumerate(text.splitlines(), 1):
        for name, rx in PATTERNS.items():
            if rx.search(line):
                hits.append('%s:%d: %s' % (label, lineno, name))   # never print the match itself


def main(argv):
    hits = []
    for path in git('ls-files', '-z').decode('utf-8', 'replace').split('\0'):
        if not path or path.endswith(('.png', '.jpg', '.gif', '.pdf')):
            continue
        try:
            with open(path, encoding='utf-8', errors='replace') as fh:
                scan_text(path, fh.read(), hits)
        except OSError:
            pass
    if '--history' in argv:
        blobs = git('rev-list', '--objects', '--all').decode().splitlines()
        for entry in blobs:
            sha = entry.split(' ')[0]
            if subprocess.run(['git', 'cat-file', '-t', sha], capture_output=True,
                              text=True).stdout.strip() != 'blob':
                continue
            scan_text('history:' + entry[:60], git('cat-file', 'blob', sha).decode('utf-8', 'replace'), hits)
    if hits:
        print('Possible secrets found (values are not printed):')
        for h in sorted(set(hits)):
            print('  ' + h)
        return 1
    print('secret scan: nothing found')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
