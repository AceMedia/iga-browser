import faulthandler;faulthandler.enable()
import json,os,sys,tempfile,threading,time
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
os.environ['QT_QPA_PLATFORM']='offscreen'
if sys.platform.startswith('linux'): os.environ['QTWEBENGINE_DISABLE_SANDBOX']='1'
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from PyQt6.QtCore import QTimer
from iga_browser import desktop
class Site(BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def do_GET(self):
  b=b'<html><head><title>Fixture</title></head><body>local test</body></html>';self.send_response(200);self.send_header('Content-Type','text/html');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
result=[]
with ThreadingHTTPServer(('127.0.0.1',0),Site) as server, tempfile.TemporaryDirectory(prefix='iga-ext-active-',ignore_cleanup_errors=True) as folder:
 threading.Thread(target=server.serve_forever,daemon=True).start();root=Path(folder);ext=root/'extension';ext.mkdir();(ext/'manifest.json').write_text(json.dumps({'manifest_version':3,'name':'IGA fixture','version':'1.0','content_scripts':[{'matches':['http://127.0.0.1/*'],'js':['content.js']}]}));(ext/'content.js').write_text("document.documentElement.dataset.igaExtensionFixture='yes'")
 def ready(app,window):
  deadline=time.monotonic()+20
  def start():
   print('starting',flush=True)
   page=window.centralWidget();view=page.agent_view()
   if view is None:QTimer.singleShot(100,start);return
   profile=view.page().profile();assert not profile.isOffTheRecord();manager=profile.extensionManager()
   def done(info):
    print('installed callback',info.isInstalled(),info.error(),flush=True)
    if not info.isInstalled():result.append('FAIL install '+info.error());window.close();return
    print('before enable',flush=True);ext_id=info.id();QTimer.singleShot(500,lambda: manager.setExtensionEnabled(next(e for e in manager.extensions() if e.id()==ext_id),True));url='http://127.0.0.1:%d/'%server.server_port
    def wait_regular():
     view.page().runJavaScript("document.documentElement?.dataset.igaExtensionFixture || ''", got_regular)
    def got_regular(value):
     if value!='yes':
      if time.monotonic()<deadline:QTimer.singleShot(200,wait_regular);return
      result.append('FAIL content script did not execute');window.close();return
     page.open_private_tab();private=page.agent_view();assert private.page().profile().isOffTheRecord()
     def private_loaded(ok):
      if not ok:result.append('FAIL private fixture load');window.close();return
      QTimer.singleShot(1200,lambda:private.page().runJavaScript("document.documentElement?.dataset.igaExtensionFixture || ''",got_private))
     def got_private(value):
      result.append('PASS regular content script, private excluded' if not value else 'FAIL extension ran in private tab');window.close()
     private.loadFinished.connect(private_loaded);page.agent_navigate(url)
    QTimer.singleShot(1200,lambda: page.agent_navigate(url));QTimer.singleShot(1800,wait_regular)
   manager.installFinished.connect(done);manager.installExtension(str(ext))
  QTimer.singleShot(100,start);QTimer.singleShot(25000,window.close)
 desktop.main([],folder=root/'profile-root',on_ready=ready);server.shutdown()
print(result,flush=True)
if result!=['PASS regular content script, private excluded']:raise SystemExit(1)
