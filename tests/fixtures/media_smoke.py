import base64,io,math,struct,sys,tempfile,threading,time,wave
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
root=Path(__file__).resolve().parents[2];sys.path.insert(0,str(root))
from PyQt6.QtCore import QPoint,QTimer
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
private_mode='--private' in sys.argv
index=1 if private_mode else 0
result=[]
with ThreadingHTTPServer(('127.0.0.1',0),Site) as server, tempfile.TemporaryDirectory(prefix='iga-media-test-',ignore_cleanup_errors=True) as folder:
 threading.Thread(target=server.serve_forever,daemon=True).start()
 def ready(app,window):
  deadline=time.monotonic()+30
  phase=['waiting'];seen_signal=[False];isolation=[None];isolation_pending=[False]
  def start():
   page=window.centralWidget();view=page.agent_view()
   if view is None:QTimer.singleShot(100,start);return
   if private_mode:
    page.open_private_tab();view=page.agent_view()
    assert page.agent_is_private() and view.page().profile().isOffTheRecord()
   from PyQt6.QtWebEngineCore import QWebEngineSettings
   view.page().settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture,False)
   view.page().setAudioMuted(True);page.agent_navigate('http://127.0.0.1:%d/'%server.server_port)
   def poll():
    try:
     values=page.caption_media();state=values[index] if len(values)>index else None
     if phase[0]=='waiting' and state:
      if state.get('playback')=='playing' and max(state.get('bands') or (0,))>0:seen_signal[0]=True
      art=page.caption_media_art()
      tabs=window.caption_tabs;container=tabs.tabButton(index,QTabBar.ButtonPosition.RightSide);leading=tabs.tabButton(index,QTabBar.ButtonPosition.LeftSide);button=leading.cover if leading else None
      if seen_signal[0] and art and art[index] is not None and button:
       if isolation[0] is None:
        if not isolation_pending[0]:
         isolation_pending[0]=True
         view.page().runJavaScript("typeof window.__igaAudioMeter === 'undefined' && typeof window.__igaAlbumArt === 'undefined'",lambda value:isolation.__setitem__(0,bool(value)))
       elif not isolation[0]:raise AssertionError('media internals visible to the site')
       else:
        assert tabs.tabRect(index).width()>=195 and button.accessibleName().startswith('Pause')
        assert button.geometry().left()==tabs.tabRect(index).left() and button.height()==tabs.tabRect(index).height()
        close=container.findChild(QToolButton,'igaTabClose');assert close and (close.width(),close.height())==(16,16)
        position=close.mapTo(tabs,QPoint(0,0));rect=tabs.tabRect(index)
        assert rect.right()-(position.x()+close.width()-1)==10 and position.y()-rect.top()==10
        group=page.create_caption_group(index,'Audio','#72c6e8');app.processEvents()
        assert page.agent_view() is view and page.caption_groups()[index].key==group
        group_handle=tabs.tabButton(index,QTabBar.ButtonPosition.LeftSide)
        assert group_handle and group_handle.accessibleName()=='Drag group Audio'
        window.set_tab_location('left');app.processEvents()
        side=window.findChild(QListWidget,'igaSideTabs');row=side.itemWidget(side.item(index))
        control=row.findChild(QToolButton,'igaMediaCover');assert control and control.accessibleName().startswith('Pause')
        phase[0]='pause';control.click()
     elif phase[0]=='pause' and state and state.get('playback')=='paused':
      assert not state.get('bands');phase[0]='navigate';page.agent_navigate('http://127.0.0.1:%d/blank'%server.server_port)
     elif phase[0]=='navigate' and page.caption_media()[index] is None and page.caption_media_art()[index] is None:
      phase[0]='close_wait';page.agent_navigate('http://127.0.0.1:%d/'%server.server_port)
     elif phase[0]=='close_wait' and state and state.get('playback')=='playing':
      window.set_tab_location('top');app.processEvents()
      control=window.caption_tabs.tabButton(index,QTabBar.ButtonPosition.RightSide)
      close=control.findChild(QToolButton,'igaTabClose') if control else None
      if close:phase[0]='closed';close.click()
     elif phase[0]=='closed' and page.caption_media()==(None,):
      if private_mode:
       assert not any('127.0.0.1' in url for url in page.session_urls())
       history=Path(folder)/'history.json'
       assert not history.exists() or '127.0.0.1' not in history.read_text()
      result.append('PASS media tab');window.close();return
     if time.monotonic()>deadline:result.append('FAIL timeout: '+repr((phase[0],state)));window.close();return
     QTimer.singleShot(200,poll)
    except Exception as error:result.append('FAIL '+repr(error));window.close()
   QTimer.singleShot(200,poll)
  QTimer.singleShot(200,start);QTimer.singleShot(35000,window.close)
 desktop.main([],folder=Path(folder),on_ready=ready);server.shutdown()
if result!=['PASS media tab']:raise SystemExit(repr(result))
print(result[0])
