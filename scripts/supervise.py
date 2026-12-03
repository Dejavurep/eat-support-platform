#!/usr/bin/env python3
"""systemd owns this parent; any child exit restarts the whole pair."""
import argparse
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from dotenv import load_dotenv
p=argparse.ArgumentParser();p.add_argument('--project',required=True);p.add_argument('--release',required=True)
a=p.parse_args();project=Path(a.project).resolve();release=Path(a.release).resolve()
load_dotenv(project/'.env',override=True)
# Only paths and local portal access policy change; model configuration is untouched.
os.environ['EAT_DATA_DIR']=str(project/'data')
os.environ['EAT_KNOWLEDGE_DB']=str(project/'data/knowledge.db')
os.environ['EAT_COOKIE_SECURE']='0' # Loopback-only service, accessed through an SSH tunnel.
children=[];stopping=False;requested_stop=False

def stop(*args):
    global stopping, requested_stop
    if args: requested_stop=True
    stopping=True
    for child in children:
        if child.poll() is None: child.terminate()

signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
try:
    children.append(subprocess.Popen([sys.executable,'-u','app/bot_v3.py'],cwd=release))
    children.append(subprocess.Popen([sys.executable,'-u','-m','portal.serve'],cwd=release))
    while not stopping:
        if any(child.poll() is not None for child in children): break
        time.sleep(1)
finally:
    stop()
    for child in children:
        try: child.wait(timeout=20)
        except subprocess.TimeoutExpired: child.kill();child.wait()
sys.exit(0 if requested_stop else 1)
