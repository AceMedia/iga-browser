"""Local, per-page media data for the browser chrome. No media leaves the page."""
from urllib.parse import urlsplit

SNAPSHOT_SCRIPT = """(() => {
  const media = Array.from(document.querySelectorAll('audio,video'));
  const active = media.find(item => !item.paused && !item.ended) || media.find(item => item.currentSrc) || null;
  const session = navigator.mediaSession;
  const metadata = session && session.metadata;
  const state = session && session.playbackState;
  const playback = active ? (!active.paused && !active.ended ? 'playing' : 'paused')
    : (state === 'playing' || state === 'paused' ? state : 'none');
  const artwork = metadata && Array.isArray(metadata.artwork)
    ? metadata.artwork.map(item => ({src: String(item.src || ''), sizes: String(item.sizes || ''), type: String(item.type || '')}))
    : [];
  return {playback, title: String(metadata?.title || ''), artist: String(metadata?.artist || ''),
          album: String(metadata?.album || ''), artwork, canControl: !!active};
})()
"""

DIAGNOSTIC_SCRIPT = """(() => {
  const elements = Array.from(document.querySelectorAll('video,audio'));
  const el = elements.find(item => !item.paused && !item.ended)
    || elements.find(item => item.error) || elements.find(item => item.currentSrc);
  if (!el) return null;
  const seconds = value => Number.isFinite(value) ? Math.min(86400, Math.max(0, Math.floor(value))) : 0;
  let state = 'playing';
  if (el.error) state = 'error';
  else if (el.ended) state = 'ended';
  else if (el.paused) state = 'paused';
  else if (el.readyState < 3 || el.seeking) state = 'buffering';
  const quality = el.getVideoPlaybackQuality?.();
  const frames = value => Number.isSafeInteger(value) ? Math.min(100000000, Math.max(0, value)) : 0;
  return {state, error: el.error?.code || 0, ready: el.readyState, network: el.networkState,
          position: seconds(el.currentTime), duration: seconds(el.duration),
          frames: frames(quality?.totalVideoFrames), dropped: frames(quality?.droppedVideoFrames),
          seek: {seeking: el.seeking,
                 buffered: Array.from({length:el.buffered.length}, (_, i) => i)
                   .some(i => el.buffered.start(i) <= el.currentTime && el.currentTime < el.buffered.end(i)),
                 source: el.currentSrc.startsWith('blob:') ? 'blob' : 'direct'}};
})()"""

TOGGLE_SCRIPT = """(async () => {
  const media = Array.from(document.querySelectorAll('audio,video'));
  const active = media.find(item => !item.paused && !item.ended) || media.find(item => item.currentSrc);
  if (!active) return {ok: false, reason: 'no controllable media element'};
  try {
    if (!active.paused && !active.ended) active.pause();
    else await active.play();
    return {ok: true};
  } catch (_) { return {ok: false, reason: 'playback was not permitted'}; }
})()
"""

METER_SCRIPT = """(() => {
  const key = '__igaAudioMeter';
  const elements = Array.from(document.querySelectorAll('audio,video'));
  const media = elements.find(el => !el.paused && !el.ended);
  let meter = window[key];
  const release = () => {
    if (!meter) return;
    try { meter.stream.getTracks().forEach(track => track.stop()); } catch (_) {}
    try { meter.context.close(); } catch (_) {}
    delete window[key];
    meter = null;
  };
  if (!media) { release(); return {status:'inactive', bands:[]}; }
  if (meter && meter.element !== media) release();
  if (media.seeking || media.readyState < 3) return {status:'unavailable', bands:[]};
  if (!meter) {
    let pendingStream = null, pendingContext = null;
    try {
      if (typeof media.captureStream !== 'function') return {status:'unavailable', bands:[]};
      const stream = pendingStream = media.captureStream();
      stream.getVideoTracks().forEach(track => track.stop());
      const tracks = stream.getAudioTracks();
      if (!tracks.length) { stream.getTracks().forEach(track => track.stop()); return {status:'unavailable',bands:[]}; }
      const context = pendingContext = new AudioContext();
      const source = context.createMediaStreamSource(new MediaStream(tracks));
      const analyser = context.createAnalyser();
      analyser.fftSize = 256;
      analyser.smoothingTimeConstant = 0;
      const gain = context.createGain();
      gain.gain.value = 0;
      source.connect(analyser); analyser.connect(gain); gain.connect(context.destination);
      meter = window[key] = {element:media, stream, context, analyser};
      context.resume().catch(() => {});
    } catch (_) {
      try { pendingStream?.getTracks().forEach(track => track.stop()); } catch (_) {}
      try { pendingContext?.close(); } catch (_) {}
      release(); return {status:'unavailable',bands:[]};
    }
  }
  const tracks = meter.stream.getAudioTracks();
  if (!tracks.length || tracks.every(track => track.muted || track.readyState !== 'live') || meter.context.state !== 'running')
    return {status:'unavailable',bands:[]};
  const data = new Uint8Array(meter.analyser.frequencyBinCount);
  meter.analyser.getByteFrequencyData(data);
  const bands = Array.from({length:8}, (_, i) => {
    const start = Math.floor(i * data.length / 8), end = Math.floor((i + 1) * data.length / 8);
    return Math.max(...data.slice(start,end));
  });
  return {status:'active',bands};
})()
"""

STOP_METER_SCRIPT = """(() => {
  const meter = window.__igaAudioMeter;
  if (!meter) return;
  try { meter.stream.getTracks().forEach(track => track.stop()); } catch (_) {}
  try { meter.context.close(); } catch (_) {}
  delete window.__igaAudioMeter;
})()"""

VIDEO_FRAME_SCRIPT = """(() => {
  const videos = Array.from(document.querySelectorAll('video'));
  const video = videos.find(v => !v.paused && !v.ended && v.videoWidth && v.videoHeight)
    || videos.find(v => v.currentSrc && v.videoWidth && v.videoHeight);
  if (!video || video.seeking || video.readyState < 2) return {status:'unavailable'};
  try {
    const canvas = document.createElement('canvas');
    canvas.width = 32; canvas.height = 32;
    const side = Math.min(video.videoWidth, video.videoHeight);
    canvas.getContext('2d').drawImage(video, (video.videoWidth-side)/2, (video.videoHeight-side)/2, side, side, 0, 0, 32, 32);
    return {status:'ready', data:canvas.toDataURL('image/png')};
  } catch (_) { return {status:'protected'}; }
})()"""

ARTWORK_SCRIPT = """(() => {
  const source = navigator.mediaSession?.metadata?.artwork?.[0]?.src;
  if (!source) return {status:'unavailable'};
  let url;
  try { url = new URL(source, location.href); } catch (_) { return {status:'unavailable'}; }
  if (!['http:','https:'].includes(url.protocol) || url.username || url.password) return {status:'unavailable'};
  const key = '__igaAlbumArt';
  let item = window[key];
  if (!item || item.url !== url.href) {
    item = window[key] = {url:url.href,status:'loading',delivered:false};
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);
    fetch(item.url,{mode:'cors',credentials:'same-origin',referrerPolicy:'no-referrer',signal:controller.signal}).then(async response => {
      const type = (response.headers.get('content-type') || '').split(';')[0].trim().toLowerCase();
      if (!response.ok || !response.body || !['image/png','image/jpeg','image/webp'].includes(type) ||
          Number(response.headers.get('content-length') || 0) > 262144) throw Error('unavailable');
      const reader = response.body.getReader(), chunks = [];
      let size = 0;
      while (true) {
        const part = await reader.read();
        if (part.done) break;
        size += part.value.length;
        if (size > 262144) { await reader.cancel(); throw Error('unavailable'); }
        chunks.push(part.value);
      }
      return new Blob(chunks,{type});
    }).then(blob => {
      const reader = new FileReader();
      reader.onload = () => { if (window[key] === item) { item.data = reader.result; item.status = 'ready'; } };
      reader.onerror = () => { item.status='unavailable'; };
      reader.readAsDataURL(blob);
    }).catch(() => { item.status='unavailable'; }).finally(() => clearTimeout(timeout));
  }
  if (item.status === 'ready' && !item.delivered) {
    item.delivered = true;
    return {status:'ready',url:item.url,data:item.data};
  }
  return {status:item.status,url:item.url};
})()
"""

def clean_snapshot(value):
    """Bound untrusted page data before presenting it in native browser controls."""
    if not isinstance(value, dict):
        return None
    state = value.get('playback')
    if state not in ('playing', 'paused'):
        return None
    def text(key):
        item = value.get(key)
        return ' '.join(item.split())[:256] if isinstance(item, str) else ''
    art = []
    items = value.get('artwork')
    if isinstance(items, list):
        for item in items[:8]:
            src = item.get('src') if isinstance(item, dict) else None
            if not isinstance(src, str) or len(src) > 2048:
                continue
            try:
                url = urlsplit(src)
                if url.scheme not in ('http', 'https') or not url.hostname or url.username or url.password:
                    continue
            except ValueError:
                continue
            art.append(src)
    return {'playback': state, 'title': text('title'), 'artist': text('artist'),
            'album': text('album'), 'artwork': art, 'can_control': value.get('canControl') is True}


def clean_bands(value):
    if not isinstance(value, dict) or value.get('status') != 'active':
        return ()
    bands = value.get('bands')
    if not isinstance(bands, list) or len(bands) != 8 or any(type(n) is not int or n < 0 or n > 255 for n in bands):
        return ()
    return tuple(bands)
