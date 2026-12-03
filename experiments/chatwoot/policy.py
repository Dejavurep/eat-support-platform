"""Offline evaluation only: no HTTP listener, API client, or model calls.

Inputs are normalized internal values, NOT a Chatwoot webhook schema.
A future adapter must authenticate, validate scope, fetch current state,
and serialize per-conversation processing before calling this policy.
"""
from dataclasses import dataclass, field
import hashlib
import hmac


def verify_signature(body, timestamp, signature, secret, now):
    """Evaluate documented account-webhook signing; reject ±5 minute replays.

    AgentBot signing support must be verified against the selected release.
    """
    if not secret or not isinstance(timestamp, str) or not timestamp.isascii() or not timestamp.isdigit():
        return False
    if len(timestamp) > 12 or abs(now - int(timestamp)) > 300:
        return False
    if not isinstance(signature, str) or not signature.isascii():
        return False
    expected = 'sha256=' + hmac.new(
        secret.encode(), timestamp.encode() + b'.' + body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


@dataclass(frozen=True)
class Scope:
    account: int
    inbox: int
    conversation: int


@dataclass(frozen=True)
class Event:
    scope: Scope
    message_id: int
    kind: str = 'message_created'
    direction: str = 'incoming'
    private: bool = False


@dataclass
class Policy:
    scope: Scope
    paused: bool = False
    seen: set = field(default_factory=set)

    def decide(self, event, *, current_status, human_assigned, needs_human=False):
        if event.scope != self.scope:
            return 'reject_scope'
        if event.kind != 'message_created' or event.direction != 'incoming' or event.private:
            return 'ignore'
        if type(event.message_id) is not int or event.message_id <= 0:
            return 'reject_message'
        if event.message_id in self.seen:
            return 'duplicate'
        self.seen.add(event.message_id)
        # Current API state, not a possibly stale webhook status, is authoritative.
        if human_assigned or current_status != 'pending':
            self.paused = True
        if self.paused:
            return 'suppress'
        if needs_human:
            self.paused = True
            return 'handover'
        return 'answer'

    def resume(self, *, authorized, current_status, human_assigned):
        if not authorized or current_status != 'pending' or human_assigned:
            return False
        self.paused = False
        return True
