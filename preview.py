"""Local UI preview. No hardware access or physical simulation."""
import argparse
import json
import math
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

web = Path(__file__).resolve().parent / 'web'
assets = {'/': 'index.html', '/index.html': 'index.html', '/three.min.js': 'three.min.js',
          '/api/model3d': 'model3d.json', '/api/meshes.bin': 'meshes.bin'}
limits = [list(map(math.degrees, row)) for row in
          zip(*(j['range'] for j in json.loads((web/'limits.json').read_text())))]


def bounded(value, lo, hi):
    value = float(value)
    if not math.isfinite(value):
        raise ValueError('非有限数值')
    return min(hi, max(lo, value))


class Preview:
    def __init__(self):
        self.q = [0.] * 7
        self.target = self.q.copy()
        self.speed = 5.
        self.width = .044
        self.live = self.enabled = True
        self.last = time.monotonic()

    def state(self):
        now = time.monotonic()
        step = (now - self.last) * (self.speed or 172)
        self.last = now
        if self.live and self.enabled:
            self.q = [q + bounded(t-q, -step, step) for q,t in zip(self.q, self.target)]
        return dict(connected=self.live, sim=True, state='界面预览 · 无物理仿真',
                    q_deg=self.q, limits_deg=limits, speed_dps=self.speed, kp=0,
                    foc=0, feedback=0, fault='', servo=dict(running=False,error_max_deg=0),
                    gripper=dict(present=True, stroke_m=self.width, mode='预览'))

    def action(self, name, data):
        self.state()
        if name == 'connect':
            if data.get('sim') is not True:
                raise ValueError('预览后端不支持真机')
            self.live = True
        elif name in ('disconnect','hold','estop','reset'):
            self.target = self.q.copy()
            if name == 'disconnect':
                self.live = False
            if name == 'estop':
                self.enabled = False
        elif name == 'enable':
            self.enabled = True
        elif not self.live or not self.enabled:
            raise ValueError('请连接并使能模拟臂')
        elif name == 'speed':
            self.speed = bounded(data['dps'], 0, 229)
        elif name == 'gripper':
            width = {'open':.044, 'close':0, 'grip':0}.get(data.get('action'), data.get('stroke_m'))
            self.width = bounded(width, 0, .044)
        elif name in ('target','jog'):
            values = data.get('q_deg')
            if values is None:
                i = data['joint']
                if type(i) != int or not 0 <= i < 7:
                    raise ValueError('无效关节')
                values = self.target.copy()
                values[i] = values[i]+data['delta'] if name == 'jog' else data['value']
            if not isinstance(values,list) or len(values) != 7:
                raise ValueError('需要七个角度')
            self.target = list(map(bounded, values, *limits))
        else:
            raise ValueError('不支持的预览操作')


arm = Preview()


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def send(self, data, mime='application/json'):
        if isinstance(data, dict):
            data = json.dumps(data).encode()
        self.send_response(200)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = self.path.split('?')[0]
        if url == '/api/state':
            return self.send(arm.state())
        if url not in assets:
            return self.send_error(404)
        path = web / assets[url]
        self.send(path.read_bytes(), {'.html':'text/html; charset=utf-8', '.js':'application/javascript',
                  '.bin':'application/octet-stream', '.json':'application/json'}[path.suffix])

    def do_POST(self):
        try:
            n = int(self.headers.get('Content-Length',0))
            if not 0 <= n <= 8192 or not self.path.startswith('/api/'):
                return self.send_error(400)
            data = json.loads(self.rfile.read(n) or b'{}')
            if not isinstance(data,dict):
                raise ValueError('需要 JSON 对象')
            arm.action(self.path[5:], data)
            self.send(dict(ok=True,state=arm.state()))
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            self.send(dict(ok=False,error=str(exc)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8420)
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    with HTTPServer(('127.0.0.1',args.port), Handler) as server:
        url = f'http://127.0.0.1:{args.port}/'
        print('界面预览 · 不连接机械臂', url, flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        server.serve_forever()
