import json
from pathlib import Path
import pytest
import knowledge
ROOT=Path(__file__).resolve().parents[2]
@pytest.fixture(autouse=True)
def db(monkeypatch): monkeypatch.setattr(knowledge,'DB_PATH',ROOT/'tests/fixtures/knowledge.db')
@pytest.mark.parametrize('query',[
    'Can ESB control my iPhone directly?',
    'How do I configure quantum entanglement for ESB?',
    'What is the weather forecast for Lahore?',
    'How do I design a Photoshop logo?',
    'ESB ESB ESB',
])
def test_unsupported_and_generic_overlap(query):
    docs=knowledge.search_knowledge(query)
    assert not docs or docs[0]['confidence']=='low'

def test_current_interface_and_specific_payment_scope():
    assert knowledge.search_knowledge('How do I pay for my ESB subscription?')[0]['id']==35
    assert knowledge.search_knowledge('How do I configure LD-Player 4 for ESB?')[0]['title']=='LD Player 4 Guide'
    assert knowledge.search_knowledge('How do I configure proxies using the Original Interface?')[0]['version']=='original'

def test_symptom_related_not_exact_solution():
    docs=knowledge.search_knowledge('MEmu gets stuck at 59% when starting.')
    assert docs[0]['confidence']=='related'
    assert 'memory' in docs[0]['excerpt'].lower()
    docs=knowledge.search_knowledge('Find MEmu ADB ports')
    assert '21503' in docs[0]['excerpt'] and '21513' in docs[0]['excerpt']

def test_memu_response_preserves_sequence_and_complete_verification():
    from reliability import evidence_fallback,format_source
    document=knowledge.search_knowledge('MEmu ADB ports')[0]
    answer=format_source(evidence_fallback(document),document)
    assert all(port in answer for port in ['21503','21513','21523','21533'])
    command=next(line for line in document['excerpt'].splitlines() if line.startswith('get-nettcpconnection'))
    assert command in answer and len(answer)<=1850
