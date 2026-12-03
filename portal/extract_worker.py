"""Resource-limited, disposable parser for uploaded documents."""
import base64
import json
import resource
import sys
resource.setrlimit(resource.RLIMIT_AS,(384*1024*1024,384*1024*1024))
resource.setrlimit(resource.RLIMIT_CPU,(10,10))
resource.setrlimit(resource.RLIMIT_FSIZE,(0,0))
from portal.ingest import extract
try:
    item=json.loads(sys.stdin.buffer.read(3*1024*1024))
    print(json.dumps({'text':extract(item['name'],base64.b64decode(item['data'],validate=True))}))
except Exception:
    print(json.dumps({'error':'Document could not be safely extracted. Use a text or Markdown file instead.'}))
