"""Synthetic policy tests; these do not prove Chatwoot interoperability."""
import hashlib
import hmac
import pytest
from experiments.chatwoot.policy import Event, Policy, Scope, verify_signature

SCOPE = Scope(1, 2, 3)


def decide(policy, message_id, **kwargs):
    return policy.decide(Event(SCOPE, message_id), current_status='pending',
                         human_assigned=False, **kwargs)


def test_handover_remains_paused_until_explicit_resume():
    p = Policy(SCOPE)
    assert decide(p, 1) == 'answer'
    assert decide(p, 2, needs_human=True) == 'handover'
    assert decide(p, 3) == 'suppress'
    assert not p.resume(authorized=False, current_status='pending', human_assigned=False)
    assert p.resume(authorized=True, current_status='pending', human_assigned=False)
    assert decide(p, 4) == 'answer'


def test_repeated_message_does_not_generate_twice():
    p = Policy(SCOPE)
    assert decide(p, 8) == 'answer'
    assert decide(p, 8) == 'duplicate'


@pytest.mark.parametrize('scope', [Scope(9, 2, 3), Scope(1, 9, 3), Scope(1, 2, 9)])
def test_scope_isolation(scope):
    p = Policy(SCOPE)
    assert p.decide(Event(scope, 1), current_status='pending', human_assigned=False) == 'reject_scope'
    assert not p.seen


@pytest.mark.parametrize('changes', [dict(kind='message_updated'), dict(direction='outgoing'), dict(private=True)])
def test_bot_echoes_edits_and_private_notes_are_ignored(changes):
    assert Policy(SCOPE).decide(Event(SCOPE, 1, **changes), current_status='pending', human_assigned=False) == 'ignore'


@pytest.mark.parametrize('status,assigned', [('open', False), ('resolved', False), ('snoozed', False), ('unknown', False), ('pending', True)])
def test_current_state_blocks_stale_pending_events(status, assigned):
    p = Policy(SCOPE)
    assert p.decide(Event(SCOPE, 9), current_status=status, human_assigned=assigned) == 'suppress'
    assert decide(p, 2) == 'suppress'  # late event cannot reactivate the bot
    assert not p.resume(authorized=True, current_status=status, human_assigned=assigned)


@pytest.mark.parametrize('message_id', [0, -1, True, '1', None])
def test_invalid_message_ids(message_id):
    assert decide(Policy(SCOPE), message_id) == 'reject_message'


def test_signatures_use_original_bytes_and_reject_replays():
    secret = 'synthetic-test-only'
    body = b'{ "event": "message_created" }'
    signature = 'sha256=' + hmac.new(secret.encode(), b'1000.' + body, hashlib.sha256).hexdigest()
    assert verify_signature(body, '1000', signature, secret, 1001)
    assert not verify_signature(body.replace(b' ', b''), '1000', signature, secret, 1001)
    assert not verify_signature(body, '1000', signature, secret, 1301)
    assert not verify_signature(body, '1000', signature, secret, 699)
    assert not verify_signature(body, '1000', signature, '', 1001)
    assert not verify_signature(body, '1000', '\u00e9', secret, 1001)


@pytest.mark.parametrize('timestamp', [None, 'invalid', '1' * 5000, '\u0661', '-1'])
def test_malformed_timestamps_fail_closed(timestamp):
    assert not verify_signature(b'{}', timestamp, 'bad', 'synthetic', 1000)
