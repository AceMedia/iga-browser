"""Local, per-page media data for the browser chrome. No media leaves the page."""
from urllib.parse import urlsplit

SNAPSHOT_SCRIPT = "(() => {\n  const media = Array.from(document.querySelectorAll('audio,video'));\n  const active = media.find(item => !item.paused && !item.ended) || media.find(item => item.currentSrc) || null;\n  const session = navigator.mediaSession;\n  const metadata = session && session.metadata;\n  const state = session && session.playbackState;\n  const playback = active ? (!active.paused && !active.ended ? 'playing' : 'paused')\n    : (state === 'playing' || state === 'paused' ? state : 'none');\n  const artwork = metadata && Array.isArray(metadata.artwork)\n    ? metadata.artwork.map(item => ({src: String(item.src || ''), sizes: String(item.sizes || ''), type: String(item.type || '')}))\n    : [];\n  return {playback, title: String(metadata?.title || ''), artist: String(metadata?.artist || ''),\n          album: String(metadata?.album || ''), artwork, canControl: !!active};\n})()\n"

TOGGLE_SCRIPT = "(async () => {\n  const media = Array.from(document.querySelectorAll('audio,video'));\n  const active = media.find(item => !item.paused && !item.ended) || media.find(item => item.currentSrc);\n  if (!active) return {ok: false, reason: 'no controllable media element'};\n  try {\n    if (!active.paused && !active.ended) active.pause();\n    else await active.play();\n    return {ok: true};\n  } catch (_) { return {ok: false, reason: 'playback was not permitted'}; }\n})()\n"

METER_SCRIPT = "(() => {\n  const key = '__igaAudioMeter';\n  const elements = Array.from(document.querySelectorAll('audio,video'));\n  const media = elements.find(el => !el.paused && !el.ended);\n  let meter = window[key];\n  const release = () => {\n    if (!meter) return;\n    try { meter.stream.getTracks().forEach(track => track.stop()); } catch (_) {}\n    try { meter.context.close(); } catch (_) {}\n    delete window[key];\n    meter = null;\n  };\n  if (!media) { release(); return {status:'inactive', bands:[]}; }\n  if (meter && meter.element !== media) release();\n  if (!meter) {\n    let pendingStream = null, pendingContext = null;\n    try {\n      if (typeof media.captureStream !== 'function') return {status:'unavailable', bands:[]};\n      const stream = pendingStream = media.captureStream();\n      const tracks = stream.getAudioTracks();\n      if (!tracks.length) { stream.getTracks().forEach(track => track.stop()); return {status:'unavailable',bands:[]}; }\n      const context = pendingContext = new AudioContext();\n      const source = context.createMediaStreamSource(new MediaStream(tracks));\n      const analyser = context.createAnalyser();\n      analyser.fftSize = 256;\n      analyser.smoothingTimeConstant = 0;\n      const gain = context.createGain();\n      gain.gain.value = 0;\n      source.connect(analyser); analyser.connect(gain); gain.connect(context.destination);\n      meter = window[key] = {element:media, stream, context, analyser};\n      context.resume().catch(() => {});\n    } catch (_) {\n      try { pendingStream?.getTracks().forEach(track => track.stop()); } catch (_) {}\n      try { pendingContext?.close(); } catch (_) {}\n      release(); return {status:'unavailable',bands:[]};\n    }\n  }\n  const tracks = meter.stream.getAudioTracks();\n  if (!tracks.length || tracks.every(track => track.muted || track.readyState !== 'live') || meter.context.state !== 'running')\n    return {status:'unavailable',bands:[]};\n  const data = new Uint8Array(meter.analyser.frequencyBinCount);\n  meter.analyser.getByteFrequencyData(data);\n  const bands = Array.from({length:8}, (_, i) => {\n    const start = Math.floor(i * data.length / 8), end = Math.floor((i + 1) * data.length / 8);\n    return Math.max(...data.slice(start,end));\n  });\n  return {status:'active',bands};\n})()\n"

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
