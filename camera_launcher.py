"""Run the console and service the fixed D435 start button in its own terminal."""
import os,sys,time,subprocess,socket,re,json,signal
from pathlib import Path
from http.server import HTTPServer,BaseHTTPRequestHandler
root=Path(__file__).resolve().parent
job=None
error=''
def running():
    try:
        with socket.create_connection(('127.0.0.1',18435),timeout=.3):return True
    except OSError:return False

class Launch(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_POST(self):
        global job,error
        origin=self.headers.get('Origin','')
        if (self.headers.get('Host')!='127.0.0.1:18436' or
            not re.fullmatch(r'http://(127\.0\.0\.1|localhost):'+str(port),origin)
            or self.path not in ('/start','/status')):
            return self.send_error(403)
        ready=running()
        if job and job.poll() is not None:
            if job.returncode:error='采集启动失败，请查看控制台终端的具体错误。'
            job=None
        if self.path=='/start' and not ready and not job:
            error=''
            if not (root/'.depth'/'bin'/'python').is_file():
                error='请先运行安装相机.command，再启动控制台。'
            elif not sys.stdin.isatty():
                error='当前控制台没有交互终端，请从访达启动新版控制台。'
            else:
                print('D435 启动请求 · 请在此处完成本机授权',flush=True)
                try:
                    job=subprocess.Popen(['/bin/bash',str(root/'capture.sh'),'--panel'],cwd=root)
                except OSError as exc:error=str(exc)
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin',origin)
        self.send_header('Content-Type','application/json')
        self.end_headers()
        self.wfile.write(json.dumps(dict(ready=ready,error='' if ready else error)).encode())

if __name__=='__main__':
    if os.geteuid()==0:sys.exit('请以普通用户运行')
    args=sys.argv[1:]
    port=int(args[args.index('--port')+1]) if '--port' in args else 8420
    if port not in range(8420,8424):
        os.execv(args[0],args)
    try:server=HTTPServer(('127.0.0.1',18436),Launch)
    except OSError:
        print('D435 启动器已被其他控制台占用',flush=True)
        os.execv(args[0],args)
    child=subprocess.Popen(args)
    server.timeout=.4
    try:
        while child.poll() is None:server.handle_request()
    except KeyboardInterrupt:pass
    finally:
        server.server_close()
        if child.poll() is None:child.terminate()
        if job and job.poll() is None:job.send_signal(signal.SIGINT)
