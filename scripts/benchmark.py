#!/usr/bin/env python3
"""Strict, deterministic comparison. Neither labels nor version rules change."""
import argparse
import hashlib
import importlib.util
import json
import sys
import time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'app'),str(ROOT/'tests/benchmark')]
from run_full_test import REGRESSION_TESTS

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def module(name,path,db):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);m.DB_PATH=db;return m

def evaluate(m,questions):
    rows=[]
    for q in questions:
        docs=m.search_knowledge(q['question'],5)
        match=lambda d:d['title'] in q.get('expected_titles',q.get('titles',[])) and d['version']==q.get('expected_version',q.get('version'))
        none=q.get('expected_none',False)
        row={'id':q['id'],'question':q['question'],'unsupported':none,
             'top1':bool(docs and match(docs[0])) if not none else None,
             'top3':any(match(d) for d in docs[:3]) if not none else None,
             'accepted':bool(docs and docs[0]['confidence']!='low'),
             'results':[{k:v for k,v in d.items() if k!='excerpt'} for d in docs]}
        rows.append(row)
    supported=[r for r in rows if not r['unsupported']];unsupported=[r for r in rows if r['unsupported']]
    return {'supported':len(supported),'top1':sum(r['top1'] for r in supported),'top3':sum(r['top3'] for r in supported),
            'supported_accepted':sum(r['accepted'] for r in supported),'unsupported':len(unsupported),
            'unsupported_rejected':sum(not r['accepted'] for r in unsupported),'rows':rows}

def main():
    p=argparse.ArgumentParser();p.add_argument('--compare',action='store_true');p.add_argument('--db',type=Path,default=ROOT/'tests/fixtures/knowledge.db');a=p.parse_args()
    qpath=ROOT/'tests/benchmark/questions.json'
    expected=json.loads((ROOT/'docs/input-hashes.json').read_text())
    assert sha(qpath)==expected['questions.json'],'Benchmark labels changed'
    questions=json.loads(qpath.read_text());assert len(questions)==60
    current=module('current',ROOT/'app/knowledge.py',a.db)
    report={'timestamp_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'scoring':'exact title AND expected version; no scoring relaxations',
            'hashes':{'database':sha(a.db),'questions':sha(qpath),'retrieval':sha(ROOT/'app/knowledge.py')},
            'current':evaluate(current,questions),'regressions':evaluate(current,REGRESSION_TESTS)}
    if a.compare: report['baseline']=evaluate(module('baseline',ROOT/'docs/baseline/knowledge.py',a.db),questions)
    (ROOT/'reports').mkdir(exist_ok=True)
    (ROOT/'reports/benchmark.json').write_text(json.dumps(report,indent=2)+'\n')
    lines=[]
    for key in ['baseline','current','regressions']:
        if key in report:
            r=report[key];lines.append(f"{key}: top1 {r['top1']}/{r['supported']}; top3 {r['top3']}/{r['supported']}; supported accepted {r['supported_accepted']}/{r['supported']}; unsupported rejected {r['unsupported_rejected']}/{r['unsupported']}")
    (ROOT/'reports/benchmark.txt').write_text('\n'.join(lines)+'\n');print('\n'.join(lines))
    c=report['current'];r=report['regressions']
    if c['top1']!=56 or c['supported_accepted']!=56 or c['unsupported_rejected']!=4 or r['top1']!=14 or r['supported_accepted']!=14: raise SystemExit('Retrieval acceptance gate failed')
if __name__=='__main__': main()
