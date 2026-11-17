"""Local viewer server: static files from out/ plus a small issue log for flagging faults on the map (report.js).
uv run python serve.py [port]   then open http://127.0.0.1:8793/x.html   (issues land in ai_run_x/issues.json;
x6.html sends ?map=x6, which keeps the next render's issues in ai_run_x6/issues.json)
"""
import json, os, sys, threading, time, urllib.parse
from functools import partial
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

ROOT = os.path.dirname(os.path.abspath(__file__))
ISSUES = os.path.join(ROOT, 'ai_run_x', 'issues.json')
MAPS = {'x': 'ai_run_x', 'x6': 'ai_run_x6'}                # ?map= -> the run folder its issues belong to
VISITORS = os.path.join(ROOT, 'ai_run_x', 'visitors.json')   # local stand-in for the production visitor counter
FIELDS = ('x', 'y', 'kind', 'note', 'zoom', 'layer')
lock = threading.Lock()
seen = {}                                                     # visitor id -> last heartbeat (live = within a minute)
try: ever = set(json.load(open(VISITORS)))
except FileNotFoundError: ever = set()

def presence(sid=None):
    now = time.time()
    with lock:
        if sid:
            seen[sid] = now
            if sid not in ever: ever.add(sid); json.dump(sorted(ever), open(VISITORS, 'w'))
        return {'total': len(ever), 'live': sum(1 for t in seen.values() if now - t < 60)}

def issues_file(path):
    m = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query).get('map', ['x'])[0]
    d = os.path.join(ROOT, MAPS.get(m, MAPS['x'])); os.makedirs(d, exist_ok=True); return os.path.join(d, 'issues.json')

def load(f):
    try: return json.load(open(f))
    except FileNotFoundError: return []

def save(f, items):
    tmp = f + '.tmp'; json.dump(items, open(tmp, 'w'), indent=1); os.replace(tmp, f)

class Handler(SimpleHTTPRequestHandler):
    def reply(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code); self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        if self.path.split('?')[0] == '/api/issues': return self.reply(200, load(issues_file(self.path)))
        if self.path.split('?')[0] == '/api/presence': return self.reply(200, presence())
        super().do_GET()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
        if self.path == '/api/presence':
            sid = str(body.get('sid', ''))[:40]
            return self.reply(200, presence(sid if sid.replace('-', '').isalnum() else None))
        if self.path.split('?')[0] != '/api/issues': return self.reply(404, {'error': 'not found'})
        f = issues_file(self.path)
        item = {k: body[k] for k in FIELDS if k in body}
        if not all(isinstance(item.get(k), (int, float)) for k in ('x', 'y')): return self.reply(400, {'error': 'x and y required'})
        with lock:
            items = load(f); item['id'] = max((i['id'] for i in items), default=0) + 1; item['at'] = time.strftime('%Y-%m-%d %H:%M')
            items.append(item); save(f, items)
        self.reply(200, item)

    def do_DELETE(self):
        if not self.path.startswith('/api/issues/'): return self.reply(404, {'error': 'not found'})
        n, f = int(self.path.split('?')[0].rsplit('/', 1)[1]), issues_file(self.path)
        with lock: save(f, [i for i in load(f) if i['id'] != n])
        self.reply(200, {'ok': True})

    def end_headers(self):                                    # always revalidate code and data, so local edits show up
        if self.path.split('?')[0].endswith(('.html', '.js', '.css', '.json', '.dzi', '.webp', '/')): self.send_header('Cache-Control', 'no-cache')   # tiles too: a re-stitch keeps their names
        super().end_headers()

    def log_message(self, *a): pass

if __name__ == '__main__':
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8793
    print(f'serving out/ on http://127.0.0.1:{port}/  (issues: {os.path.relpath(ISSUES, ROOT)})', flush=True)
    ThreadingHTTPServer(('127.0.0.1', port), partial(Handler, directory=os.path.join(ROOT, 'out'))).serve_forever()
