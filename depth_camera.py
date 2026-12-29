"""D435 depth, aligned RGB and stereo IR. No robot interface."""
import base64, io, json, re, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import numpy as np
from PIL import Image
import pyrealsense2 as rs

PORT=18435
def camera_frames():
    ctx=rs.context()
    dev=next((d for d in ctx.devices if 'D435' in d.get_info(rs.camera_info.name) or d.get_info(rs.camera_info.product_id).lower()=='0b07'),None)
    if dev is None:
        raise RuntimeError('SDK 未检测到 D435，请检查 USB 连接和本机相机权限')
    serial=dev.get_info(rs.camera_info.serial_number)
    for fps,rgb,ir in [(30,True,True),(15,True,True),(15,True,False),(30,False,True),(30,False,False)]:
        label='深度'+(' + RGB' if rgb else '')+(' + 左右红外' if ir else '')+f' @ {fps} fps'
        print('尝试',label,file=sys.stderr,flush=True)
        pipe=rs.pipeline(ctx)
        cfg=rs.config()
        cfg.enable_device(serial)
        cfg.enable_stream(rs.stream.depth,640,480,rs.format.z16,fps)
        if rgb: cfg.enable_stream(rs.stream.color,640,480,rs.format.rgb8,fps)
        if ir:
            for side in (1,2):
                cfg.enable_stream(rs.stream.infrared,side,640,480,rs.format.y8,fps)
        started=False
        try:
            pipe.start(cfg)
            started=True
            align=rs.align(rs.stream.depth) if rgb else None
            deadline=time.monotonic()+10
            reason='未收到帧组'
            count=0
            while True:
                if time.monotonic()>deadline: raise RuntimeError(reason)
                ok,fs=pipe.try_wait_for_frames(1000)
                if not ok: continue
                f=fs.get_depth_frame()
                left=fs.get_infrared_frame(1) if ir else None
                right=fs.get_infrared_frame(2) if ir else None
                color=fs.get_color_frame() if rgb else None
                missing=[name for name,needed,frame in [('depth',True,f),('RGB',rgb,color),('IR1',ir,left),('IR2',ir,right)] if needed and not frame]
                if missing:
                    reason='缺帧 '+','.join(missing)
                    continue
                if rgb:
                    color=align.process(fs).get_color_frame()
                    if not color:
                        reason='彩色对齐失败'
                        continue
                raw=np.asanyarray(f.get_data()).copy()
                if not np.any(raw) and count<6:
                    reason='初始深度全零'
                    continue
                count+=1
                if count<4:continue
                if count==4:print('正在采集',label,file=sys.stderr,flush=True)
                deadline=time.monotonic()+5
                reason='连续 5 秒未收到完整帧'
                yield (raw,f.get_units(),f.profile.as_video_stream_profile().intrinsics,f.get_frame_number(),
                       *(np.asanyarray(i.get_data()).copy() if i else None for i in (color,left,right)))
        except RuntimeError as exc:
            print(label,'失败：',exc,file=sys.stderr,flush=True)
        finally:
            if started:pipe.stop()
        time.sleep(.6)
    raise RuntimeError('全部模式均失败，请检查相机占用及 USB 连接')

def offline():
    from PIL import ImageDraw,ImageFont
    img=Image.new('RGB',(640,480),(12,19,32))
    ImageDraw.Draw(img).text((320,240),'STREAM OFFLINE',anchor='mm',fill='#b3c1d5',font=ImageFont.load_default(size=28))
    return jpeg(np.asarray(img))

def jpeg(array):
    buf=io.BytesIO()
    Image.fromarray(array).save(buf,'JPEG',quality=85)
    return base64.b64encode(buf.getvalue()).decode()

def encode(raw,unit,intr,num,color,left,right,u,v):
    z=raw.astype(np.float32)*unit
    a=np.clip((z-.15)/1.35,0,1)
    rgb=np.stack([255*(1-a)**3,200*(1-a*a)+20,255*(1-(1-a)**3)],axis=-1).astype('uint8')
    rgb[raw==0]=0
    dist=float(z[v,u])
    xyz=rs.rs2_deproject_pixel_to_point(intr,[u,v],dist) if dist>0 else None
    # Use the calibrated depth rays; skip invalid pixels.
    rays=depth_rays(intr)
    points=rays*z[::4,::4,None]
    unavailable=offline() if color is None or left is None else None
    return dict(hasRGB=color is not None,hasIR=left is not None,frame=num,pixel=[u,v],xyz=xyz,valid=round(float(np.mean(raw>0))*100,1),
                image=jpeg(rgb),color=jpeg(color) if color is not None else unavailable,left=jpeg(left) if left is not None else unavailable,right=jpeg(right) if right is not None else unavailable,
                points=base64.b64encode(points.astype('<f4').tobytes()).decode())

_ray_key=None
_rays=None
def depth_rays(k):
    global _rays,_ray_key
    key=(k.fx,k.fy,k.ppx,k.ppy,int(k.model),tuple(k.coeffs))
    if key!=_ray_key:
        _rays=np.array([[rs.rs2_deproject_pixel_to_point(k,[x,y],1.0)
                         for x in range(0,640,4)] for y in range(0,480,4)],dtype=np.float32)
        _ray_key=key
    return _rays

lock=threading.Lock()
stream=None
last=0
def close():
    global stream
    if stream is not None:
        stream.close()
        stream=None

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_POST(self):
        global stream,last
        origin=self.headers.get('Origin','')
        if self.path=='/stop' and self.headers.get('Host')=='127.0.0.1:18435' and re.fullmatch(r'http://(127\.0\.0\.1|localhost):842[0-3]',origin):
            self.send_response(200)
            self.send_header('Access-Control-Allow-Origin',origin)
            self.end_headers()
            self.wfile.write(b'{}')
            self.server.stopping=True
            return
        match=re.fullmatch(r'/frame/([0-9]{1,3})/([0-9]{1,3})',self.path)
        if (self.headers.get('Host')!=f'127.0.0.1:{PORT}' or not re.fullmatch(r'http://(?:localhost|127\.0\.0\.1):842[0-3]',origin)
            or not match or int(match[1])>=640 or int(match[2])>=480):
            return self.send_error(403)
        with lock:
            try:
                if stream is None: stream=capture()
                result=encode(*next(stream),int(match[1]),int(match[2]))
                last=time.monotonic()
            except Exception as e:
                close()
                result={'error':str(e)}
        data=json.dumps(result).encode()
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin',origin)
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        self.wfile.write(data)

def write_frames():
    # stdout is a pipe to the unprivileged reader, never a network socket.
    for raw,unit,k,n,color,left,right in camera_frames():
        meta=[unit,n,k.fx,k.fy,k.ppx,k.ppy,int(k.model),k.coeffs,color is not None,left is not None]
        sys.stdout.buffer.write((json.dumps(meta)+chr(10)).encode()+raw.tobytes())
        for array in (color,left,right):
            if array is not None:sys.stdout.buffer.write(array.tobytes())
        sys.stdout.buffer.flush()

def read_frames(src):
    while True:
        line=src.readline(2048)
        if not line: raise RuntimeError('采集进程已退出，请检查终端上方的 USB 错误')
        unit,n,fx,fy,px,py,model,coeff,rgb,ir=json.loads(line)
        data=src.read(640*480*2)
        if len(data)!=640*480*2: raise RuntimeError('深度帧不完整')
        def read_plane(shape):
            data=src.read(int(np.prod(shape)))
            return np.frombuffer(data,dtype=np.uint8).reshape(shape)
        color=read_plane((480,640,3)) if rgb else None
        left,right=[read_plane((480,640)) for _ in range(2)] if ir else (None,None)
        k=rs.intrinsics()
        k.width=640;k.height=480;k.fx=fx;k.fy=fy;k.ppx=px;k.ppy=py
        k.model=rs.distortion(model);k.coeffs=coeff
        yield np.frombuffer(data,dtype=np.uint16).reshape(480,640),unit,k,n,color,left,right

latest=None
failure=None
def receive(frames):
    global latest,failure
    try:
        for frame in frames: latest=(time.monotonic(),frame)
    except Exception as e:
        failure=str(e)
        print('采集中断：',failure,flush=True)

def capture():
    while True:
        if failure: raise RuntimeError(failure)
        item=latest
        if not item or time.monotonic()-item[0]>1: raise RuntimeError('深度帧已过期')
        yield item[1]

def probe(frames):
        for i in range(3):
            raw,unit,k,n,color,left,right=next(frames)
            y,x=np.nonzero(raw)
            if not len(x): raise RuntimeError('深度帧全为零')
            j=np.argmin((x-320)**2+(y-240)**2)
            d=encode(raw,unit,k,n,color,left,right,int(x[j]),int(y[j]))
            for field in ('image','color','left','right','points'): del d[field]
            print('D435 实测 (XYZ 米)',d,flush=True)

def main():
    global last
    if '--send' in sys.argv:
        write_frames()
        return
    if '--serve' not in sys.argv:
        frames=camera_frames()
        try: probe(frames)
        finally: frames.close()
        return
    import os
    if os.geteuid()==0: raise RuntimeError('网页服务必须由普通用户启动')
    frames=read_frames(sys.stdin.buffer)
    probe(frames)
    threading.Thread(target=receive,args=(frames,),daemon=True).start()
    with ThreadingHTTPServer(('127.0.0.1',PORT),Handler) as server:
        server.timeout=.5
        print('三帧实测通过，返回控制台点击「开启全部画面」。相机持续采集，Ctrl+C 退出。',flush=True)
        server.stopping=False
        while not failure and not server.stopping:
            server.handle_request()
            with lock:
                if time.monotonic()-last>3: close()
        if server.stopping: os._exit(0)
        raise RuntimeError(failure)

if __name__=='__main__':
    import os
    try: main()
    except (BrokenPipeError,KeyboardInterrupt): os._exit(0)
    except Exception as e:
        print('D435:',e,file=sys.stderr,flush=True)
        if 'power state' in str(e):
            print('请关闭占用 D435 的预览，重新插拔后重试。仍失败请检查 USB 权限。',file=sys.stderr,flush=True)
        os._exit(1)
