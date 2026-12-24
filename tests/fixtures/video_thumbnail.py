import os, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
os.environ['QT_QPA_PLATFORM']='offscreen'
os.environ['QTWEBENGINE_CHROMIUM_FLAGS']='--disable-gpu'
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from PyQt6.QtCore import QTimer
from PyQt6.QtWebEngineCore import QWebEngineSettings
from iga_browser import desktop
HTML=b'''<canvas id="c" width="64" height="64"></canvas><video id="v" muted autoplay></video><script>
const c=document.querySelector('#c'),ctx=c.getContext('2d');
ctx.fillStyle='red';ctx.fillRect(0,0,64,64);
setInterval(()=>{ctx.fillStyle=Date.now()%2000<1000?'red':'blue';ctx.fillRect(0,0,64,64)},100);
v.srcObject=c.captureStream(10);v.play();</script>'''
class Server(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_GET(self):
        self.send_response(200);self.send_header('Content-Type','text/html');self.end_headers();self.wfile.write(HTML)
result=[]
with ThreadingHTTPServer(('127.0.0.1',0),Server) as server, tempfile.TemporaryDirectory(prefix='iga-video-',ignore_cleanup_errors=True) as folder:
    threading.Thread(target=server.serve_forever,daemon=True).start()
    def ready(app,window):
        def start():
            page=window.centralWidget();view=page.agent_view()
            if view is None: QTimer.singleShot(100,start);return
            view.page().settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture,False)
            page.agent_navigate('http://127.0.0.1:%d/'%server.server_port)
            deadline=time.monotonic()+15;seen=[]
            def poll():
                try:
                    data=page.caption_media();art=page.caption_media_art()
                    if data and data[0] and art and art[0] is not None:
                        assert not data[0]['artwork']
                        first=art[0].pixmap(32,32).toImage(); color=first.pixelColor(0,0).name()
                        # The first frame can arrive before the video has decoded one: wait for a real frame.
                        if color in ('#ff0000','#0000ff'):
                            result.append('PASS video frame fallback');window.close();return
                        seen.append(color)
                    if time.monotonic()>deadline: result.append('FAIL frame timeout '+repr((data,art,seen[-3:])));window.close();return
                    QTimer.singleShot(200,poll)
                except Exception as e:
                    result.append('FAIL '+repr(e));window.close()
            QTimer.singleShot(200,poll)
        QTimer.singleShot(300,start);QTimer.singleShot(20000,window.close)
    desktop.main([],folder=Path(folder),on_ready=ready)
    server.shutdown()
print(result)
if not result or not result[0].startswith('PASS'):raise SystemExit(1)
