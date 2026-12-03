"""Pure response policy helpers, shared by tests and the Discord adapter."""
import re

FOLLOWUP=re.compile(r'^(?:it\b|that\b|this\b|yes\b|no\b|same\b|still\b|all\b|every\b|what (?:next|about|is the port sequence)|and\b)',re.I)
TOPIC=re.compile(r'\b(?:memu|mumu|blue\s*stacks|ld[ -]*player|nox|proxy|proxies|dashboard|farming|profile|cli|command line)\b',re.I)

def redact(text):
    text=re.sub(r'(?i)\b(?:token|password|secret|api[_ -]?key)\s*[:=]\s*\S+','[credential removed]',text)
    return re.sub(r'\b[A-Za-z0-9_-]{24,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{25,}\b','[token removed]',text)

def retrieval_query(history):
    users=[re.sub(r'^\[[^\]]*\]:\s*','',h['content']) for h in history if h['role']=='user']
    if not users: return ''
    if len(users) > 1:
        users = [
            u for i, u in enumerate(users)
            if i == 0 or not re.match(
                r'^(?:the )?(?:upgrade|update) was\b', u, re.I
            )
        ]
    current=users[-1]
    details = bool(re.search(r"\b(?:version|android)\s*(?:version)?\s*[:=v]?\s*\d", current, re.I))
    new_request = bool(re.search(r"\?|\b(?:how|why|configure|install|setup|set up|switch|instead|new question)\b", current, re.I))
    if TOPIC.search(current) and not FOLLOWUP.search(current) and not (details and not new_request): return current[:1800]
    context = [current]
    for previous in reversed(users[:-1]):
        context.insert(0, previous)
        version_details = bool(re.search(r"\b(?:version|android)\s*(?:version)?\s*[:=v]?\s*\d", previous, re.I))
        question = bool(re.search(r"\?|\b(?:how|why|configure|install|setup|set up|switch|instead|new question)\b", previous, re.I))
        if question or (TOPIC.search(previous) and not FOLLOWUP.search(previous) and not version_details):
            break
    return ' '.join(context)[-3500:]

def diagnostics(history):
    text=' '.join(h['content'] for h in history if h['role']=='user').lower()
    if not re.search(r'\b(?:version|android)\s*[:=]?\s*\d',text):
        return 'Which product version and Android version are affected?'
    if not re.search(r'\b(?:all|every|one|single)\b.{0,25}\binstance',text):
        return 'Does this affect one instance or every instance?'
    if re.search(r'\b(?:upgrade|update) was to\s+memu\b', text):
        return 'You confirmed that MEmu was upgraded. Please ask a support administrator to review this case; the related guide does not establish a verified fix.'
    if '59%' in text and re.search(r'\b(?:upgrade|update)', text):
        return 'Was the upgrade to MEmu, Windows, the graphics driver, or Evony?'
    return 'Which exact error message or failed step should a support administrator review?' 

def evidence_fallback(document):
    if not document: return 'I could not find documentation covering that request. Please ask an EmulatorAutomation support administrator to review it.'
    excerpt=document['excerpt'].strip()
    if document.get('title', '').lower() == 'proxy guide' and len(excerpt) <= 1500:
        return 'The published guide gives these instructions:\n\n' + excerpt
    if 'memu port pattern explanation' in excerpt.lower():
        # Preserve the documented sequence AND the complete verification
        # command. Never calculate or substitute a remembered port base.
        lines=[line.strip() for line in excerpt.splitlines() if line.strip()]
        selected=[line for line in lines if (
            line.lower().startswith(('the first port starts at:', 'every port after',
                'get-nettcpconnection', 'the bot application can help', 'rename each instance'))
            or re.fullmatch(r'\d{4,6}',line))]
        answer='Documented MEmu port sequence and verification:\n\n'+'\n'.join(('```powershell\n'+line+'\n```') if line.lower().startswith('get-nettcpconnection') else line for line in selected)
        if selected and len(answer)<=1450:
            return answer
    # A bounded extract is safe when the model is unavailable. Signal excerpts,
    # never present partial quoted content as a complete procedure.
    return 'Here is the relevant documentation extract. Check the full source for the complete procedure:\n\n'+excerpt[:1100]

def validate_answer(answer,document):
    if not answer or len(answer)>1400 or '<think>' in answer.lower(): return False
    if re.search(r'https?://|@everyone|@here|<@',answer): return False
    numbered_text=re.sub(r'(?m)^\s*\d{1,2}[.)]\s+', '', answer)
    numbers=set(re.findall(r'\b\d+(?:\.\d+)*\b',numbered_text))
    evidence=set(re.findall(r'\b\d+(?:\.\d+)*\b',document['excerpt']))
    return numbers<=evidence

def format_source(answer,document):
    if not document: return answer[:1800]
    url=document['url']
    interface='New Interface' if document['version']=='new-ui' else 'Original Interface'
    if url.startswith('https://'):
        label='Related official guide' if document['confidence']=='related' else 'Official guide'
        suffix=f'\n\n**{label} ({interface}):**\n{url}'
    else:
        suffix=f"\n\n**Published internal document ({interface}):** {document['title']}"
    return answer[:max(100,1850-len(suffix))]+suffix
