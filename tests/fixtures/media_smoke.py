import base64,io,math,struct,sys,tempfile,threading,time,wave
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
root=Path(__file__).resolve().parents[2];sys.path.insert(0,str(root))
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QListWidget,QTabBar,QToolButton
from iga_browser import desktop
buf=io.BytesIO()
with wave.open(buf,'wb') as out:
 out.setnchannels(1);out.setsampwidth(2);out.setframerate(8000)
 out.writeframes(b''.join(struct.pack('<h',int(12000*math.sin(2*math.pi*440*i/8000))) for i in range(96000)))
src=base64.b64encode(buf.getvalue()).decode()
html_template=('''<audio id="a" src="data:audio/wav;base64,'''+src+'''" controls></audio><script>navigator.mediaSession.metadata=new MediaMetadata({title:'Fixture track',artist:'Fixture artist',artwork:[{src:'http://127.0.0.1:PORT/art.png'}]});document.querySelector('audio').play()</script>''').encode()
class Site(BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def do_GET(self):
  if self.path=='/art.png':body=(root/'iga_browser/art/iga-icon.png').read_bytes();kind='image/png'
  elif self.path=='/blank':body=b'<title>Blank</title>';kind='text/html'
  else:body=html_template.replace(b'PORT',str(self.server.server_port).encode());kind='text/html'
  self.send_response(200);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
result=[]
with ThreadingHTTPServer(('127.0.0.1',0),Site) as server, tempfile.TemporaryDirectory(prefix='iga-media-test-',ignore_cleanup_errors=True) as folder:
 threading.Thread(target=server.serve_forever,daemon=True).start()
 def ready(app,window):
  deadline=time.monotonic()+20
  phase=['waiting'];seen_signal=[False]
  def start():
   page=window.centralWidget();view=page.agent_view()
   if view is None:QTimer.singleShot(100,start);return
   from PyQt6.QtWebEngineCore import QWebEngineSettings
   view.page().settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture,False)
   view.page().setAudioMuted(True);page.agent_navigate('http://127.0.0.1:%d/'%server.server_port)
   def poll():
    try:
     values=page.caption_media();state=values[0] if values else None
     if phase[0]=='waiting' and state:
      if state.get('playback')=='playing' and max(state.get('bands') or (0,))>0:seen_signal[0]=True
      art=page.caption_media_art()
      tabs=window.caption_tabs;button=tabs.tabButton(0,QTabBar.ButtonPosition.LeftSide)
      if seen_signal[0] and art and art[0] is not None and button:
       assert tabs.tabRect(0).width()>=195 and button.accessibleName().startswith('Pause')
       window.set_tab_location('left');app.processEvents()
       side=window.findChild(QListWidget,'igaSideTabs');row=side.itemWidget(side.item(0))
       control=row.findChild(QToolButton,'igaMediaButton');assert control and control.accessibleName().startswith('Pause')
       phase[0]='pause';control.click()
     elif phase[0]=='pause' and state and state.get('playback')=='paused':
      assert not state.get('bands');phase[0]='navigate';page.agent_navigate('http://127.0.0.1:%d/blank'%server.server_port)
     elif phase[0]=='navigate' and page.caption_media()==(None,) and page.caption_media_art()==(None,):
      result.append('PASS media tab');window.close();return
     if time.monotonic()>deadline:result.append('FAIL timeout: '+repr((phase[0],state)));window.close();return
     QTimer.singleShot(200,poll)
    except Exception as error:result.append('FAIL '+repr(error));window.close()
   QTimer.singleShot(200,poll)
  QTimer.singleShot(200,start);QTimer.singleShot(24000,window.close)
 desktop.main([],folder=Path(folder),on_ready=ready);server.shutdown()
if result!=['PASS media tab']:raise SystemExit(repr(result))
print(result[0])
