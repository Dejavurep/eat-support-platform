import asyncio
import sqlite3
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
import pytest
import bot_v3
from reliability import retrieval_query,redact,diagnostics,validate_answer,format_source
from telemetry import Telemetry

class Typing:
    async def __aenter__(self): return self
    async def __aexit__(self,*a): return False
class Channel:
    id=10
    def typing(self): return Typing()

def message(mid=1,author=20,content='How do I configure MEmu?',reference=None):
    return NS(id=mid,author=NS(id=author,display_name=f'u{author}',bot=False),content=content,
              reference=reference,channel=Channel(),reply=AsyncMock(return_value=NS(id=mid+1000)),
              webhook_id=None,attachments=[],mentions=[],guild=NS(id=1))

def bot(tmp_path):
    b=bot_v3.EATSupportBot();b.dedupe_db=tmp_path/'dedupe.db';b.telemetry=Telemetry(tmp_path/'portal.db')
    b.initialize_dedupe_db();b.initialize_case_memory()
    b._connection.user=NS(id=99,display_name='agent')
    return b

DOC={'id':25,'title':'MEmu Guide','url':'https://www.emulatorautomation.com/Documentation/new-ui/memu','version':'new-ui','confidence':'strong','excerpt':'Use port 21503. Next port 21513.'}

def test_duplicate_claim_recovery_and_data(tmp_path):
    async def run():
        b=bot(tmp_path)
        assert b.claim_support_message(1,10)
        assert not b.claim_support_message(1,10)
        with sqlite3.connect(b.dedupe_db) as c: c.execute('UPDATE support_messages SET updated_at=0')
        assert b.claim_support_message(1,10)
        assert b.complete_support_message(1)
        assert not b.claim_support_message(1,10)
        assert b.claim_support_message(2,10);b.release_support_message(2);assert b.claim_support_message(2,10)
        await b.close()
    asyncio.run(run())

def test_query_policy_and_redaction():
    h=[{'role':'user','content':'[Alice]: MEmu stuck at 59%'},{'role':'user','content':'[Alice]: all instances'}]
    assert '59%' in retrieval_query(h)
    h.append({'role':'user','content':'[Alice]: How do I configure proxies?'})
    assert '59%' not in retrieval_query(h)
    assert 'password' not in redact('password=hello12345')
    assert not validate_answer('Use port 9999.',DOC)
    assert validate_answer('1. Use port 21503.',DOC)
    assert not validate_answer('@everyone visit https://evil.test',DOC)
    assert 'every instance' not in diagnostics([{'role':'user','content':'All instances use version 9 Android 7'}])
    assert 'internal document' in format_source('text',dict(DOC,url='upload:abc'))
    assert len(format_source('x'*3000,DOC))<=1850

def test_direct_case_persistence_and_duplicate(tmp_path):
    async def run():
        b=bot(tmp_path);m=message()
        b.history[(10,20)].append({'role':'user','content':m.content})
        b.retrieve_knowledge=AsyncMock(return_value=DOC)
        b.generate_response=AsyncMock(return_value='Use port 21503.')
        await b.respond_directly(m,10);await b.respond_directly(m,10)
        assert m.reply.await_count==1
        case=b.get_case_by_message(1001);assert case['opener_id']==20
        assert len(b.get_case_events(case['case_id']))==2
        follow=message(2,20,'What about the next one?',NS(message_id=1001))
        b.history[(10,20)].append({'role':'user','content':follow.content})
        await b.respond_directly(follow,10)
        assert len(b.get_case_events(case['case_id']))==4
        assert b.generate_response.await_args[0][0][-1]['content']==follow.content
        await b.close()
    asyncio.run(run())

def test_member_history_isolation_and_foreign_case(tmp_path):
    async def run():
        b=bot(tmp_path)
        b.retrieve_knowledge=AsyncMock(return_value=DOC);b.generate_response=AsyncMock(return_value='Documented answer.')
        first=message(1,20,'MEmu private unrelated issue')
        first.mentions=[b.user]
        second=message(2,30,'How do I configure proxies?')
        second.mentions=[b.user]
        await b.on_message(first);await b.on_message(second)
        assert 'MEmu private' not in b.retrieve_knowledge.await_args[0][0]
        third=message(3,30,'Follow-up',NS(message_id=1001));third.mentions=[b.user]
        await b.on_message(third)
        assert b.get_case_by_message(1003)['opener_id']==30
        assert 'MEmu private' not in b.retrieve_knowledge.await_args[0][0]
        await b.close()
    asyncio.run(run())

def test_model_fallback_and_related_diagnostics(tmp_path):
    class BrokenSession:
        def post(self,*a,**k): raise asyncio.TimeoutError()
    async def run():
        b=bot(tmp_path);b.session=BrokenSession()
        h=[{'role':'user','content':'How do I configure MEmu?'}]
        assert 'extract' in await b.generate_response(h,DOC)
        assert '21503' in await b.generate_response(h,DOC)
        assert 'does not confirm' in await b.generate_response(h,dict(DOC,confidence='related'))
        assert 'could not find' in await b.generate_response(h,None)
        b.session=None;await b.close()
    asyncio.run(run())

def test_queue_cap_timeout_and_release(tmp_path):
    async def run():
        b=bot(tmp_path);b.waiting=8
        with pytest.raises(RuntimeError):
            async with b.model_slot(): pass
        b.waiting=0
        with pytest.raises(ValueError):
            async with b.model_slot(): raise ValueError()
        assert b.waiting==0 and b.ai_lock._value==1
        await b.close()
    asyncio.run(run())

def test_case_redaction_resolution_validation(tmp_path):
    async def run():
        b=bot(tmp_path);cid=b.create_support_case(1,1,1,'token=super-secret')
        b.add_case_event(cid,1,1,'a','support_question','password=super-secret')
        assert 'super-secret' not in b.get_case_events(cid)[0]['content']
        with pytest.raises(ValueError): b.update_support_case(cid,'bad')
        assert b.update_support_case(cid,'resolved','fixed')
        assert not b.get_active_cases(1)
        await b.close()
    asyncio.run(run())

def test_telemetry_failure_does_not_break_bot(tmp_path):
    t=Telemetry(tmp_path/'missing'/'portal.db');t.write('direct','sent')
    t=Telemetry(tmp_path/'portal.db');t.write('direct','sent',100,DOC)
    with sqlite3.connect(t.path) as c:
        assert c.execute('SELECT outcome,guide_id FROM activity').fetchone()==('sent',25)
        assert c.execute('SELECT count(*) FROM heartbeat').fetchone()[0]==1

def test_resolution_negation_and_direct_followup(tmp_path):
    assert not bot_v3.looks_resolved('It is not fixed yet')
    assert bot_v3.looks_resolved('That worked, fixed now')
    async def run():
        b=bot(tmp_path);m=message(1);b.history[(10,20)].append({'role':'user','content':m.content})
        b.retrieve_knowledge=AsyncMock(return_value=DOC);b.generate_response=AsyncMock(return_value='Use guide.')
        await b.respond_directly(m,10)
        follow=message(2,20,'That worked',NS(message_id=1001))
        b.history[(10,20)].append({'role':'user','content':follow.content})
        await b.respond_directly(follow,10)
        assert b.get_case_by_message(1001)['status']=='resolved'
        assert b.generate_response.await_count==1
        await b.close()
    asyncio.run(run())

def test_configured_model_expression_is_unchanged():
    import ast
    from pathlib import Path
    root=Path(__file__).resolve().parents[2]
    def assignment(path,name):
        tree=ast.parse(path.read_text())
        return next(ast.dump(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in n.targets))
    for name in ['MODEL','OLLAMA_URL']:
        assert assignment(root/'app/bot_v3.py',name)==assignment(root/'docs/baseline/bot_v3.py',name)

def test_proactive_does_not_persist_unrelated_member_question(tmp_path,monkeypatch):
    import time
    monkeypatch.setattr(bot_v3,'PROACTIVE_DELAY',0)
    async def run():
        b=bot(tmp_path);channel=Channel();original=message(1,20,'How do I configure MEmu?')
        channel.fetch_message=AsyncMock(return_value=original)
        cid=b.create_support_case(10,1,20,original.content)
        b.create_support_case(10,2,30,'Why does NOX crash?')
        b.channel_events[10].extend([
            {'message_id':1,'author_id':20,'author_name':'first','content':original.content,'timestamp':time.monotonic()},
            {'message_id':2,'author_id':30,'author_name':'other','content':'Why does NOX crash?','timestamp':time.monotonic()},
        ])
        b.retrieve_knowledge=AsyncMock(return_value=DOC);b.generate_response=AsyncMock(return_value='Use the guide.')
        task=asyncio.create_task(b.delayed_proactive_response(channel));b.pending_tasks[10]=task
        await task
        assert original.reply.await_count==1
        assert all('NOX' not in e['content'] for e in b.get_case_events(cid))
        assert 'NOX' not in b.retrieve_knowledge.await_args[0][0]
        await b.close()
    asyncio.run(run())
