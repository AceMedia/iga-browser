import os,sys,tempfile,threading,time
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
os.environ['QT_QPA_PLATFORM']='offscreen';os.environ['QTWEBENGINE_CHROMIUM_FLAGS']='--disable-gpu'
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from PyQt6.QtCore import QTimer,QSettings
from iga_browser import desktop
class Site(BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def do_GET(self):
  if self.path.startswith('/frame'):
   body=b'<script>parent.postMessage(document.cookie,"*")</script>'
  else:
   suffix='?read' if '?read' in self.path else ''
   body=(f'<script>window.result="pending";onmessage=e=>window.result=e.data</script><iframe src="http://localhost:{self.server.server_port}/frame{suffix}"></iframe>').encode()
  self.send_response(200);self.send_header('Content-Type','text/html')
  if self.path.startswith('/frame') and '?read' not in self.path:self.send_header('Set-Cookie','iga_private_cookie=present; Max-Age=3600; Path=/; SameSite=None; Secure')
  self.end_headers();self.wfile.write(body)
allowed='--allow' in sys.argv;out=[]
with ThreadingHTTPServer(('127.0.0.1',0),Site) as server,tempfile.TemporaryDirectory(prefix='iga-private-cookie-',ignore_cleanup_errors=True) as folder:
 threading.Thread(target=server.serve_forever,daemon=True).start()
 settings=QSettings(str(Path(folder)/'settings.ini'),QSettings.Format.IniFormat);settings.setValue('iga_allow_tracking',allowed);settings.sync()
 def ready(app,window):
  def start():
   page=window.centralWidget()
   if page.agent_view() is None:QTimer.singleShot(100,start);return
   page.open_private_tab();view=page.agent_view();assert page.agent_is_private()
   url='http://127.0.0.1:%d/'%server.server_port
   def loaded(ok):
    if not ok:out.append('FAIL first load');window.close();return
    def first(value):
     out.append(value);view.loadFinished.disconnect(loaded)
     page.close_caption_tab(1);app.processEvents();page.open_private_tab()
     fresh=page.agent_view();assert page.agent_is_private()
     def second_loaded(ok):
      if ok:QTimer.singleShot(1200,lambda:fresh.page().runJavaScript('window.result',lambda result:(out.append(result),window.close())))
     fresh.loadFinished.connect(second_loaded);page.agent_navigate(url+'?read')
    QTimer.singleShot(1200,lambda:view.page().runJavaScript('window.result',first))
   view.loadFinished.connect(loaded);page.agent_navigate(url)
  QTimer.singleShot(100,start);QTimer.singleShot(15000,window.close)
 desktop.main([],folder=Path(folder),on_ready=ready);server.shutdown()
print('tracking allowed:',allowed,'private iframe result:',out,flush=True)
expected=['iga_private_cookie=present' if allowed else '', '']
if out!=expected:raise SystemExit('FAIL expected '+repr(expected))
print('PASS private cookies respect setting and session isolation')
