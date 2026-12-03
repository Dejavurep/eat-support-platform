"""Bounded document extraction and public HTTPS documentation fetching."""
import http.client
import ipaddress
import socket
import ssl
import io
import zipfile
from pathlib import Path
from urllib.parse import urlsplit, unquote
from xml.etree import ElementTree
from bs4 import BeautifulSoup

MAX_BYTES=2*1024*1024
MAX_TEXT=500000
ALLOWED_HOSTS={'www.emulatorautomation.com','emulatorautomation.com'}

def validate_url(url):
    p=urlsplit(url)
    if (p.scheme!='https' or p.hostname not in ALLOWED_HOSTS or p.port not in (None,443)
        or p.username or p.password or not p.path.lower().startswith('/documentation/') or p.fragment
        or any(ch in url for ch in '\r\n\\')):
        raise ValueError('Use an HTTPS EmulatorAutomation documentation URL.')
    decoded=unquote(p.path)
    if '..' in decoded.split('/') or '\\' in decoded or any(ord(c)<32 for c in decoded):
        raise ValueError('Invalid documentation path.')
    return p

class PublicHTTPS(http.client.HTTPSConnection):
    def connect(self):
        addresses=socket.getaddrinfo(self.host,443,type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise ValueError('Non-public destination rejected.')
        # Connect to the exact checked address, with TLS hostname verification.
        sock=socket.create_connection(addresses[0][4][:2],timeout=self.timeout)
        try:
            self.sock=ssl.create_default_context().wrap_socket(sock,server_hostname=self.host)
        except BaseException:
            sock.close(); raise

def fetch(url):
    p=validate_url(url)
    c=PublicHTTPS(p.hostname,timeout=12)
    try:
        c.request('GET',p.path+('?' + p.query if p.query else ''),headers={'User-Agent':'EAT-Knowledge-Admin/1.0','Accept':'text/html'})
        r=c.getresponse()
        if r.status!=200 or 'text/html' not in r.getheader('Content-Type','').lower():
            raise ValueError('Expected a successful HTML page; redirects are not followed.')
        data=r.read(MAX_BYTES+1)
        if len(data)>MAX_BYTES: raise ValueError('Page exceeds 2 MiB.')
        return safe_extract('page.html',data)
    finally:
        c.close()

def extract(filename,data):
    if len(data)>MAX_BYTES: raise ValueError('Upload exceeds 2 MiB.')
    ext=Path(filename).suffix.lower()
    if ext in {'.txt','.md'}:
        text=data.decode('utf-8-sig')
    elif ext in {'.html','.htm'}:
        soup=BeautifulSoup(data,'html.parser')
        for tag in soup(['script','style','nav','header','footer','iframe','form']): tag.decompose()
        main=soup.find('main') or soup.find('article') or soup
        text=main.get_text('\n',strip=True)
    elif ext=='.pdf':
        from pypdf import PdfReader
        reader=PdfReader(io.BytesIO(data),strict=True)
        if reader.is_encrypted or len(reader.pages)>100: raise ValueError('PDF must be unencrypted and at most 100 pages.')
        parts=[]
        for page in reader.pages:
            # Bound decompressed streams before text extraction.
            stream=page.get_contents()
            if stream and len(stream.get_data())>MAX_BYTES*4: raise ValueError('PDF page too large.')
            parts.append(page.extract_text() or '')
            if sum(map(len,parts))>MAX_TEXT: raise ValueError('Extracted text too large.')
        text='\n'.join(parts)
    elif ext=='.docx':
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist())>MAX_BYTES*8 or len(z.infolist())>1000:
                raise ValueError('Expanded document too large.')
            xml=z.read('word/document.xml')
            if b'<!DOCTYPE' in xml or b'<!ENTITY' in xml: raise ValueError('XML declarations rejected.')
            root=ElementTree.fromstring(xml)
            text='\n'.join(''.join(p.itertext()) for p in root.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p'))
    else:
        raise ValueError('Supported files: TXT, MD, HTML, PDF and DOCX.')
    text=text.replace('\x00','').strip()
    if not text or len(text)>MAX_TEXT: raise ValueError('Document is empty or extracted text exceeds 500,000 characters.')
    return text


def safe_extract(filename,data):
    import base64
    import json
    import os
    import subprocess
    import sys
    if len(data)>MAX_BYTES: raise ValueError('Upload exceeds 2 MiB.')
    root=Path(__file__).resolve().parents[1]
    try:
        result=subprocess.run([sys.executable,'-m','portal.extract_worker'],
            input=json.dumps({'name':filename,'data':base64.b64encode(data).decode()}),
            text=True,capture_output=True,timeout=15,cwd=root,
            env={'PATH':os.defpath,'PYTHONPATH':str(root),'LANG':'C.UTF-8'})
        parsed=json.loads(result.stdout)
        if result.returncode or 'error' in parsed: raise ValueError(parsed.get('error','Extraction failed.'))
        return parsed['text']
    except (subprocess.TimeoutExpired,KeyError,json.JSONDecodeError):
        raise ValueError('Document extraction exceeded safe limits. Use a text or Markdown file.') from None
