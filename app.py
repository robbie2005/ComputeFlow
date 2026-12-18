import socket
import json
import sqlite3
import threading
import time
import urllib.request
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import psutil

from history import export_csv

ROOT = Path(__file__).resolve().parent
HOST = '127.0.0.1:8765'
GIB = 1024**3
BENCH = 'Explain how a computer schedules tasks in exactly five complete sentences.'
pending = []
recent = deque(maxlen=30)
active = None
lock = threading.Condition()
db = sqlite3.connect(ROOT / 'metrics.db', check_same_thread=False)
db.execute('CREATE TABLE IF NOT EXISTS runs (stamp INTEGER, model TEXT, kind TEXT, tokens INTEGER, speed REAL, latency REAL, wait REAL)')
samples = deque(maxlen=90)


def api(path, body=None):
    data = json.dumps(body).encode() if body else None
    req = urllib.request.Request('http://127.0.0.1:11434/api/' + path, data,
                                 {'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=180 if body else 2) as response:
        return json.load(response)


def models():
    return {m['name']: m['size'] for m in api('tags')['models']
            if m['size'] and not m.get('remote_host') and 'cloud' not in m['name']}


def choose(queue, warm, now):
    # Allow locality to reorder jobs only while the oldest has waited <15s.
    if now - queue[0]['at'] < 15:
        for i, job in enumerate(queue):
            if job['model'] == warm:
                return i
    return 0


def warm_model(previous, loaded):
    """Only give priority to a model that is still resident."""
    return previous if previous in loaded else None


def worker():
    global active
    warm = None
    while True:
        with lock:
            lock.wait_for(lambda: pending)
        # Ollama may have evicted the last model during an idle period.
        try:
            loaded = {m['name'] for m in api('ps')['models']}
        except OSError:
            loaded = set()
        warm = warm_model(warm, loaded)
        with lock:
            job = active = pending.pop(choose(pending, warm, time.monotonic()))
            job['state'] = 'Running'
        name = job['model']
        start = time.monotonic()
        try:
            if name not in loaded:
                if warm in loaded:
                    api('generate', dict(model=warm, keep_alive=0))
                if psutil.virtual_memory().available < job['size'] * 1.15 + GIB / 2:
                    raise ValueError('Low available RAM. Close other apps or select a smaller model.')
            result = api('chat', dict(model=name, messages=job['messages'], stream=False,
                                      keep_alive='2m', options=dict(num_predict=128 if job['kind']=='Benchmark' else 512,
                                                                    temperature=0, num_ctx=2048)))
            elapsed = time.monotonic() - start
            warm = name
            count = result['eval_count']
            speed = count * 1e9 / result['eval_duration']
            with lock:
                db.execute('INSERT INTO runs VALUES(?,?,?,?,?,?,?)',
                           (int(time.time()), name, job['kind'], count, speed, elapsed, start-job['at']))
                db.commit()
                job.update(state='Done', answer=result['message']['content'], speed=speed)
        except Exception as exc:
            job.update(state='Failed', answer=str(exc))
        finally:
            with lock:
                recent.appendleft(job)
                active = None


def monitor():
    while True:
        cpu = psutil.cpu_percent(interval=1)
        mem = psutil.virtual_memory()
        with lock:
            samples.append([cpu, mem.percent, round(mem.available/GIB, 2), round(mem.total/GIB, 1)])


class Handler(BaseHTTPRequestHandler):
    def reply(self, data, code=200, mime='application/json'):
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(code)
        self.send_header('Content-Type', mime)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.headers.get('Host') != HOST:
            return self.reply({}, 403)
        if self.path == '/':
            return self.reply((ROOT/'index.html').read_bytes(), mime='text/html; charset=utf-8')
        if self.path == '/runs.csv':
            with lock:
                rows = db.execute('SELECT * FROM runs ORDER BY rowid').fetchall()
            return self.reply(export_csv(rows), mime='text/csv; charset=utf-8')
        if self.path != '/state':
            return self.reply({}, 404)
        try:
            catalog = models()
            loaded = [m['name'] for m in api('ps')['models']]
        except OSError:
            catalog, loaded = None, []
        with lock:
            jobs = ([active] if active else []) + pending + list(recent)
            state = dict(models=catalog, loaded=loaded, samples=list(samples),
                         jobs=[{k:v for k,v in j.items() if k != 'messages'} for j in jobs],
                         runs=db.execute('SELECT * FROM runs ORDER BY rowid DESC LIMIT 100').fetchall())
        self.reply(state)

    def do_POST(self):
        if (self.path != '/jobs' or self.headers.get('Host') != HOST or
                self.headers.get('Origin') != 'http://' + HOST or
                self.headers.get('Content-Type') != 'application/json'):
            return self.reply({}, 403)
        try:
            length = int(self.headers['Content-Length'])
            if not 0 < length <= 32000:
                raise ValueError
            data = json.loads(self.rfile.read(length))
            name = data['model']
            size = models()[name]
            bench = data['benchmark']
            messages = [dict(role='user', content=BENCH)] if bench else data['messages']
            if not isinstance(messages, list) or not messages or any(
                    m['role'] not in ('user','assistant') or not isinstance(m['content'], str)
                    or set(m) != {'role','content'} for m in messages):
                raise ValueError
            with lock:
                if len(pending) >= 20:
                    return self.reply({}, 429)
                ident = str(time.time_ns())
                pending.append(dict(id=ident, at=time.monotonic(), model=name, size=size,
                                    kind='Benchmark' if bench else 'Chat', messages=messages, state='Queued'))
                lock.notify()
            self.reply(dict(id=ident))
        except (ValueError, TypeError, KeyError, OSError):
            self.reply({}, 400)


class LocalServer(ThreadingHTTPServer):
    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.bind(self.server_address)
        self.server_name, self.server_port = self.server_address


if __name__ == '__main__':
    server = LocalServer(('127.0.0.1', 8765), Handler)
    for task in (monitor, worker):
        threading.Thread(target=task, daemon=True).start()
    print('Open http://' + HOST, flush=True)
    server.serve_forever()
