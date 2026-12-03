#!/usr/bin/env python3
"""Offline security checks; this is not an online vulnerability advisory scan."""
import ast
import hashlib
import json
import re
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
failures=[];checked=0
for folder in ['app','portal','scripts']:
    for path in (ROOT/folder).rglob('*.py'):
        tree=ast.parse(path.read_text());checked+=1
        for node in ast.walk(tree):
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in {'eval','exec'}: failures.append(str(path)+': dynamic execution')
            if isinstance(node,ast.keyword) and node.arg=='shell' and isinstance(node.value,ast.Constant) and node.value.value is True: failures.append(str(path)+': shell execution')
        if re.search(r'\b[A-Za-z0-9_-]{24,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{25,}\b',path.read_text()): failures.append(str(path)+': possible embedded Discord token')
if (ROOT/'.env').exists() and not (ROOT/'.env').is_symlink(): failures.append('Real .env must not be included in deliverable')
expected=json.loads((ROOT/'docs/input-hashes.json').read_text())
for name in ['knowledge.py','bot_v3.py']:
    if hashlib.sha256((ROOT/'docs/baseline'/name).read_bytes()).hexdigest()!=expected[name]: failures.append('Baseline modified: '+name)
report={'python_files_checked':checked,'checks':['AST syntax','no eval/exec','no shell=True','no embedded Discord tokens','baseline hashes','no bundled environment secrets'],
        'failures':failures,'limitations':['Dependency advisory databases not queried; no CVE-clean claim.','No production penetration test or external identity provider validation.']}
(ROOT/'reports/security.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
if failures: sys.exit(1)
