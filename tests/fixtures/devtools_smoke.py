import sys,tempfile,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from PyQt6.QtCore import QTimer,QSettings,Qt
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QDockWidget
from iga_browser import desktop
result=[]
with tempfile.TemporaryDirectory(prefix='iga-devtools-test-',ignore_cleanup_errors=True) as folder:
 settings=QSettings(str(Path(folder)/'settings.ini'),QSettings.Format.IniFormat);settings.setValue('theme','dark');settings.sync()
 def ready(app,window):
  def start():
   page=window.centralWidget()
   if page.agent_view() is None:QTimer.singleShot(100,start);return
   regular=page.agent_view().page()
   try:
    page.open_devtools();app.processEvents();dock=window.findChild(QDockWidget,'igaDevToolsDock')
    assert dock and window.dockWidgetArea(dock)==Qt.DockWidgetArea.BottomDockWidgetArea
    assert page.agent_view().page().devToolsPage() is dock.widget().page()
    for where,area in [('left',Qt.DockWidgetArea.LeftDockWidgetArea),('right',Qt.DockWidgetArea.RightDockWidgetArea),('bottom',Qt.DockWidgetArea.BottomDockWidgetArea)]:
     page.place_devtools(where);app.processEvents();assert not dock.isFloating() and window.dockWidgetArea(dock)==area
    page.place_devtools('window');app.processEvents();assert dock.isFloating()
    page.place_devtools('bottom');app.processEvents();assert not dock.isFloating()
    frontend=dock.widget().page()
    dock.close();assert not dock.isVisible()
    page.open_devtools();app.processEvents()
    assert dock.isVisible() and page.agent_view().page().devToolsPage() is frontend
   except Exception as error:result.append('FAIL docking: '+repr(error));window.close();return
   js="(()=>{const s=getComputedStyle(document.body);return {bg:s.backgroundColor,colour:s.color,primary:s.getPropertyValue('--sys-color-primary').trim()}})()"
   deadline=time.monotonic()+40
   def read_dark():
    def got(value):
     if not isinstance(value,dict) or value.get('bg')!='rgb(28, 26, 32)':
      if time.monotonic()<deadline:QTimer.singleShot(250,read_dark);return
      result.append('FAIL dark: '+repr(value));window.close();return
     actions=[a for a in window.findChildren(QAction) if a.text()=='Light']
     if not actions:result.append('FAIL missing light action');window.close();return
     actions[0].trigger();QTimer.singleShot(500,read_light)
    dock.widget().page().runJavaScript(js,got)
   def read_light():
    def got(value):
     if not isinstance(value,dict) or value.get('bg')!='rgb(246, 239, 244)':
      if time.monotonic()<deadline:QTimer.singleShot(250,read_light);return
      result.append('FAIL light: '+repr(value))
     else:
      try:
       page.open_private_tab();app.processEvents()
       private=page.agent_view().page();assert page.agent_is_private() and private.profile().isOffTheRecord()
       page.open_devtools();app.processEvents()
       inspector=private.devToolsPage()
       assert inspector is not None and inspector.profile() is private.profile()
       page.close_caption_tab(1);app.processEvents()
       assert regular.devToolsPage() is not None
       result.append('PASS dock and theme')
      except Exception as error:result.append('FAIL private: '+repr(error))
     window.close()
    dock.widget().page().runJavaScript(js,got)
   QTimer.singleShot(250,read_dark)
  QTimer.singleShot(200,start);QTimer.singleShot(55000,window.close)
 desktop.main([],folder=Path(folder),on_ready=ready)
if result!=['PASS dock and theme']:raise SystemExit(repr(result))
print(result[0])
