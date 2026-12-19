"""Exercise the real vanilla frontend with installed headless Chrome.

Requires GraphFix on localhost:8765 with a disposable CONVERSATION_DB and
LLM_PROVIDER=disabled. A temporary localhost proxy injects the test driver;
application assets are not changed. No third-party browser package is required.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import http.client
import html as html_parser
import re
import json
import subprocess
import threading
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRIVER = r"""
(async () => {
  const wait = async (condition) => { for (let i=0;i<300;i++) {
    if (condition()) return; await new Promise(r=>setTimeout(r,100));
  } throw new Error('Timed out waiting for UI state'); };
  const assert = (value, message) => { if (!value) throw new Error(message); };
  try {
    await wait(()=>!document.querySelector('#submit').disabled);
    if (sessionStorage.getItem('smoke-reload')) {
      assert(document.querySelector('#model').value === 'iRobot Roomba 4100', 'Model did not survive reload');
      assert(document.querySelector('#conversation').textContent.includes('filter'), 'Conversation did not survive reload');
      assert(document.querySelector('#diagnostic-graph').textContent.includes('Observation'), 'Graph did not survive reload');
      const viewport={inner:innerWidth,client:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,wide:[...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>innerWidth+1).slice(0,12).map(e=>({tag:e.tagName,id:e.id,width:e.getBoundingClientRect().width}))};
      assert(viewport.scroll<=innerWidth+1, 'Restored layout overflows '+JSON.stringify(viewport));
      const output=document.createElement('pre'); output.id='smoke-result'; output.style.display='none'; output.textContent='PASS: chat, observation, graph, new case, restore, reload';
      output.dataset.viewport=JSON.stringify(viewport); document.body.append(output);
      if (parent !== window) parent.postMessage({graphfixSmoke:output.textContent, viewport}, location.origin); window.scrollTo(0,0);
      await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))); return;
    }
    assert(!localStorage.getItem('graphfix_session_id'), 'Opening the app created a session');
    document.querySelector('#mode').value='tiered_graph';
    assert(document.documentElement.scrollWidth <= window.innerWidth + 1, 'Horizontal overflow');
    const questionBox = document.querySelector('#question');
    questionBox.focus();
    assert(document.activeElement === questionBox, 'Question cannot receive focus');
    const shiftEnter = new KeyboardEvent('keydown', {key:'Enter', shiftKey:true, bubbles:true, cancelable:true});
    questionBox.dispatchEvent(shiftEnter);
    assert(!shiftEnter.defaultPrevented, 'Shift+Enter was incorrectly submitted');
    document.querySelector('#brand').value='iRobot';
    document.querySelector('#appliance').value='vacuum';
    document.querySelector('#model').value='Roomba 4100';
    document.querySelector('#symptom').value='air filter clogged with dust';
    const submit = async question => {
      document.querySelector('#question').value=question;
      document.querySelector('#question').dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true, cancelable:true}));
      await wait(()=>!document.querySelector('#submit').disabled);
    };
    await submit('How do I clean the air filter?');
    assert(document.querySelector('#sources').textContent.includes('4100'), 'Real catalog sources missing');
    await submit('The filter is damaged.');
    await submit('I inspected it again; it is intact.');
    assert(document.querySelector('#diagnostic-graph').textContent.includes('CONTRADICTS_OBSERVATION'), 'Contradiction missing');
    const procedures = document.querySelectorAll('#conversation details').values();
    assert([...procedures].filter(d=>d.querySelector('.chat-steps')).length===1, 'Procedure repeated');
    assert(document.querySelector('#conversation').textContent.includes('filter'), 'No conversation');
    assert(document.querySelector('#diagnostic-graph').textContent.includes('Observation'), 'No graph observation');
    assert(!document.querySelector('#possible-causes').textContent.includes('Possible filter issue'), 'Title invented a fault');
    const savedFetch=window.fetch;
    window.fetch=async()=>{throw new Error('Browser test: simulated network failure');};
    await submit('Network error rendering check');
    assert(document.querySelector('#message').textContent.includes('simulated network failure'), 'Network error hidden');
    window.fetch=savedFetch;
    const first=document.querySelector('#case-history').value;
    document.querySelector('#new-case').click();
    await wait(()=>!document.querySelector('#submit').disabled);
    assert(document.querySelector('#case-history').value==='', 'New conversation was persisted as an empty case');
    const state = await (await fetch(`/api/session/${localStorage.getItem('graphfix_session_id')}`)).json();
    assert(state.cases.length===1 && state.active_case_id===null, 'Blank case persisted');
    assert(document.querySelector('#model').value==='', 'New case inherited model');
    document.querySelector('#case-history').value=first;
    document.querySelector('#case-history').dispatchEvent(new Event('change'));
    await wait(()=>!document.querySelector('#submit').disabled);
    assert(document.querySelector('#model').value==='iRobot Roomba 4100', 'Restore failed');
    sessionStorage.setItem('smoke-reload','1'); location.reload();
  } catch(error) {
    const output=document.createElement('pre'); output.id='smoke-result'; output.style.display='none'; output.textContent='FAIL: '+error.message;
    document.body.append(output);
    if (parent !== window) parent.postMessage({graphfixSmoke:output.textContent, viewport:{inner:innerWidth}},location.origin);
  }
})();
"""


class Proxy(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def forward(self):
        if self.path == '/viewport':
            # Chrome enforces a minimum desktop window width. A same-origin
            # iframe gives the real app an exact CSS viewport, including 390px.
            data = ("<!doctype html><html><head><style>html,body{margin:0;overflow:hidden}"
                    "iframe{border:0;display:block}</style></head><body>"
                    f'<iframe src="/" width="{self.server.viewport_width}" height="900"></iframe>'
                    "<script>addEventListener('message',event=>{if(event.origin!==location.origin||!event.data.graphfixSmoke)return;"
                    "const p=document.createElement('pre');p.id='smoke-result';p.style.display='none';"
                    "p.dataset.viewport=JSON.stringify(event.data.viewport);p.textContent=event.data.graphfixSmoke;document.body.append(p);});</script></body></html>").encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html')
            self.end_headers()
            self.wfile.write(data)
            return
        if self.path == '/smoke.js':
            self.send_response(200)
            self.send_header('Content-Type', 'text/javascript')
            self.end_headers()
            self.wfile.write(DRIVER.encode())
            return
        body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
        conn = http.client.HTTPConnection('127.0.0.1', 8765, timeout=90)
        conn.request(self.command, self.path, body=body, headers={'Content-Type': 'application/json'})
        response = conn.getresponse()
        data = response.read()
        if self.path == '/':
            data = data.replace(b'</body>', b'<script defer src="/smoke.js"></script></body>')
        self.send_response(response.status)
        self.send_header('Content-Type', response.getheader('Content-Type', 'text/plain'))
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)
        conn.close()

    do_GET = forward
    do_POST = forward


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--width', type=int, default=1365)
    parser.add_argument('--report', default='browser_smoke_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.json')
    args = parser.parse_args()
    server = ThreadingHTTPServer(('127.0.0.1', 8766), Proxy)
    server.viewport_width = args.width
    threading.Thread(target=server.serve_forever, daemon=True).start()
    (ROOT / 'backups').mkdir(exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix='browser-smoke-', dir=ROOT / 'backups'))
    try:
        result = subprocess.run([
            r'C:\Program Files\Google\Chrome\Application\chrome.exe',
            '--headless=new', '--force-device-scale-factor=1', '--run-all-compositor-stages-before-draw', '--disable-features=PaintHolding', '--disable-gpu', '--disable-extensions', '--disable-background-networking',
            '--no-first-run', '--no-default-browser-check', f'--user-data-dir={profile}',
            f'--window-size={max(args.width, 600)},900', f'--screenshot={profile / "screenshot.png"}',
            '--dump-dom', '--virtual-time-budget=60000', 'http://127.0.0.1:8766/viewport'],
            capture_output=True, timeout=120, creationflags=subprocess.CREATE_NO_WINDOW)
        html = result.stdout.decode('utf-8', errors='replace')
        (profile / 'dom.html').write_text(html, encoding='utf-8')
        match = re.search(r'<pre id="smoke-result"[^>]*>(.*?)</pre>', html, re.S)
        result_message = html_parser.unescape(match.group(1)) if match else 'No browser result'
        viewport_match = re.search(r'data-viewport="([^"]+)"', html)
        viewport = json.loads(html_parser.unescape(viewport_match.group(1))) if viewport_match else {}
        passed = result_message.startswith('PASS:') and viewport.get('inner') == args.width
        report = {'passed': passed, 'browser_exit_code': result.returncode,
                  'checks': 'chat, observation, graph, new case, restore, reload',
                  'live_llm': False, 'result': result_message, 'viewport': viewport, 'requested_width': args.width, 'artifacts': str(profile),
                  'extra_checks': ['real catalog model', 'keyboard Enter/Shift+Enter', 'focus', 'overflow', 'network error', 'no invented fault', 'no cases on load or New Case', 'contradictory observations', 'procedure shown once']}
        (ROOT / 'data/reports' / args.report).write_text(json.dumps(report, indent=2), encoding='utf-8')
        print(json.dumps(report))
        raise SystemExit(0 if passed else 1)
    finally:
        server.shutdown()
