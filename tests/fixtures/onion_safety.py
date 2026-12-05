import os,sys,tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch
os.environ['QT_QPA_PLATFORM']='offscreen';os.environ['QTWEBENGINE_CHROMIUM_FLAGS']='--disable-gpu'
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from PyQt6.QtCore import QTimer, QUrl, QSettings
from PyQt6.QtTest import QTest
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineUrlRequestInfo, QWebEngineUrlRequestInterceptor
from iga_browser import desktop,browser,tor_browser
class Request:
 def __init__(self,url,kind): self.url=QUrl(url);self.kind=kind;self.blocked=False
 def requestUrl(self):return self.url
 def firstPartyUrl(self):return QUrl('https://example.com/')
 def resourceType(self):return self.kind
 def block(self,value):self.blocked=value
result=[]
with tempfile.TemporaryDirectory(prefix='iga-onion-',ignore_cleanup_errors=True) as folder:
 if '--tracking-allowed' in sys.argv:
  prefs=QSettings(str(Path(folder)/'settings.ini'),QSettings.Format.IniFormat);prefs.setValue('iga_allow_tracking',True);prefs.sync()
 def ready(app,window):
  def check():
   try:
    view=window.centralWidget()
    if view.agent_view() is None:QTimer.singleShot(100,check);return
    assert browser.is_onion_address('https://foo.Bar.ONION./page')
    assert browser.is_onion_address('https://example.onion%2e/')
    assert not browser.is_onion_address('https://onion.example/')
    assert browser.to_url('example.onion') == ('url','http://example.onion')
    assert browser.to_url('example.onion.', browser.GOOGLE) == ('url','http://example.onion.')
    assert browser.to_url('example.onion.:8080', browser.GOOGLE) == ('url','http://example.onion.:8080')
    assert browser.to_url('example.onion%2e', browser.GOOGLE) == ('url','http://example.onion%2e')
    assert browser.to_url('onion', browser.GOOGLE)[0] == 'search'
    onion='https://example.onion/'
    with patch.object(window,'show_tor_settings') as settings:
     window.open_onion(onion)
     settings.assert_called_once_with(onion)
    prefs=QSettings(str(Path(folder)/'settings.ini'),QSettings.Format.IniFormat)
    prefs.setValue('tor_windows',True);prefs.sync()
    with patch.object(window,'open_tor_tab') as open_tab:
     window.open_onion(onion)
     open_tab.assert_called_once_with(onion)
    with patch('subprocess.Popen') as start:
     first=MagicMock();first.poll.return_value=None
     second=MagicMock();second.poll.return_value=None
     start.side_effect=[first,second]
     window.open_tor_window(onion);window.open_tor_window(onion)
     assert start.call_count==2
     dirs=[call.kwargs['env']['IGA_TOR_STATUS_DIR'] for call in start.call_args_list]
     assert dirs[0]!=dirs[1]
     tor_browser.publish_status(dirs[0],'connecting',25)
     tor_browser.publish_status(dirs[1],'connected')
     assert window.tor_session_states()==['Tor is connecting: 25%.','Tor is connected.']
     command=start.call_args.args[0]
     assert command[-2:]==['--tor',onion],command
     assert window.private_window_open()
     first.poll.return_value=0;assert window.private_window_open()
     second.poll.return_value=0;assert not window.private_window_open()
     assert not window.tor_session_states()
     assert not any(Path(path).exists() for path in dirs)
    from PyQt6.QtWidgets import QCheckBox, QDialog, QPushButton
    modal=[]
    def inspect_settings():
     dialog=app.activeModalWidget()
     if isinstance(dialog,QDialog):
      modal.append((dialog.windowTitle(), dialog.findChild(QCheckBox).isChecked(),
                    any('Install or update Tor' in button.text() for button in dialog.findChildren(QPushButton))))
      dialog.reject()
    QTimer.singleShot(100,inspect_settings)
    QTimer.singleShot(1500,lambda: app.activeModalWidget() and app.activeModalWidget().reject())
    window.show_tor_settings()
    assert modal==[('Tor settings',True,True)],modal
    def launch_from_settings():
     dialog=app.activeModalWidget()
     if isinstance(dialog,QDialog):
      launch=next(button for button in dialog.findChildren(QPushButton) if button.text()=='Open Tor tab')
      if launch.isEnabled() and not launch.icon().isNull():
       launch.click()
      else:
       dialog.reject()
    with patch.object(tor_browser.tor_install,'installed',return_value=('fixture',Path(sys.executable))), \
         patch.object(window,'open_tor_tab') as open_tab:
     QTimer.singleShot(100,launch_from_settings)
     QTimer.singleShot(1500,lambda: app.activeModalWidget() and app.activeModalWidget().reject())
     window.show_tor_settings(onion)
     open_tab.assert_called_once_with(onion)
    prefs.setValue('tor_windows',False);prefs.sync()
    installed=[]
    def stage_bundle(_root,_progress):
     installed.append(('fixture',Path(sys.executable)))
     return installed[0]
    def install_from_setup():
     dialog=app.activeModalWidget()
     assert dialog.windowTitle()=='Set up Tor'
     install=next(button for button in dialog.findChildren(QPushButton) if button.text()=='Install Tor and open tab')
     assert install.isVisible() and install.isEnabled()
     assert not dialog.findChild(QCheckBox).isVisible()
     install.click()
    with patch.object(tor_browser.tor_install,'installed',side_effect=lambda _root: installed[0] if installed else None), \
         patch.object(tor_browser.tor_install,'stage',side_effect=stage_bundle) as stage, \
         patch.object(tor_browser,'which',return_value=None), patch.object(window,'open_tor_tab') as open_tab:
     QTimer.singleShot(70,install_from_setup)
     QTimer.singleShot(1500,lambda: app.activeModalWidget() and app.activeModalWidget().reject())
     window.show_tor_settings(onion)
     stage.assert_called_once()
     open_tab.assert_called_once_with(onion)
    prefs.sync()
    assert prefs.value('tor_windows',False,type=bool)
    handed=[];window.open_onion=handed.append
    view.key_act('address')
    from PyQt6.QtWidgets import QLineEdit
    field=view.findChild(QLineEdit,'tabfield');field.setText(onion);field.returnPressed.emit();app.processEvents()
    assert handed==[onion] and not browser.is_onion_address(view.agent_view().url().toString())
    page=view.agent_view().page()
    assert not page.acceptNavigationRequest(QUrl(onion),QWebEnginePage.NavigationType.NavigationTypeLinkClicked,True)
    QTest.qWait(30);assert handed==[onion,onion]
    filt=page.profile().findChildren(QWebEngineUrlRequestInterceptor)[0]
    req=Request(onion,QWebEngineUrlRequestInfo.ResourceType.ResourceTypeImage);filt.interceptRequest(req);assert req.blocked
    req=Request('https://example.com/',QWebEngineUrlRequestInfo.ResourceType.ResourceTypeImage);filt.interceptRequest(req);assert not req.blocked
    window.tor_mode=True
    req=Request(onion,QWebEngineUrlRequestInfo.ResourceType.ResourceTypeImage);filt.interceptRequest(req);assert not req.blocked
    window.tor_mode=False
    view.open_private_tab();private=view.agent_view().page();assert private.profile().isOffTheRecord()
    assert not private.acceptNavigationRequest(QUrl(onion),QWebEnginePage.NavigationType.NavigationTypeLinkClicked,True)
    QTest.qWait(30);assert handed==[onion,onion,onion]
    result.append('PASS onion navigation and resource isolation')
   except Exception as e:
    import traceback;traceback.print_exc();result.append('FAIL '+repr(e))
   window.close()
  QTimer.singleShot(400,check);QTimer.singleShot(15000,window.close)
 desktop.main([],folder=Path(folder),on_ready=ready)
print(result)
if not result or not result[0].startswith('PASS'):raise SystemExit(1)
