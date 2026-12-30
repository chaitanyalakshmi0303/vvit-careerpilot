"""
VVIT CareerPilot - Autonomous Multilingual Voice Agent Console Component
Features:
- Safe JSON-encoded template interpolation (no JS injection)
- Explicit browser capability detection for SpeechRecognition & speechSynthesis
- Actionable inline error notices for microphone permission denial, missing mic,
  network errors, unsupported browsers, and missing TTS voice packs
- Strict locale-to-voice matching with clear warning when OS lacks Indic voice pack
- Copy Transcript button + safe postMessage / same-origin URL bridge
"""

import json
import html as html_lib
import streamlit.components.v1 as components

from language_config import get_language_config


def _esc(val: object) -> str:
    return html_lib.escape("" if val is None else str(val))


def render_voice_agent_console(
    latest_reply_text: str,
    selected_language: str = "English",
    autoplay: bool = False,
    height: int = 275,
) -> None:
    escaped_reply = json.dumps(latest_reply_text or "").replace("</", "<\\/")
    cfg = get_language_config(selected_language)
    lang_code = cfg.get("ttsLocale", "en-IN")
    js_lang_name = json.dumps(selected_language).replace("</", "<\\/")
    js_lang_code = json.dumps(lang_code).replace("</", "<\\/")
    js_autoplay = "true" if autoplay else "false"

    voice_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    padding: 12px 16px;
    background: linear-gradient(145deg, rgba(15, 23, 42, 0.96), rgba(9, 14, 28, 0.96));
    border: 1px solid rgba(56, 189, 248, 0.18);
    border-radius: 12px;
    font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    color: #F8FAFC;
    overflow: hidden;
  }}
  .header {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 6px;
    gap: 8px;
  }}
  .title-wrap {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
  .title {{
    font-size: 0.82rem;
    font-weight: 700;
    color: #38BDF8;
    text-transform: uppercase;
    letter-spacing: 0.05em;
  }}
  .lang-chip {{
    font-size: 0.72rem;
    font-weight: 600;
    padding: 2px 8px;
    border-radius: 999px;
    background: rgba(129, 140, 248, 0.15);
    border: 1px solid rgba(129, 140, 248, 0.35);
    color: #A5B4FC;
  }}
  .status-pill {{
    font-size: 0.7rem;
    font-weight: 700;
    padding: 3px 10px;
    border-radius: 999px;
    background: rgba(100, 116, 139, 0.2);
    border: 1px solid rgba(148, 163, 184, 0.25);
    color: #CBD5E1;
    white-space: nowrap;
  }}
  .status-listening {{ background: rgba(56, 189, 248, 0.22); border-color: #38BDF8; color: #38BDF8; animation: pulse-blue 1.4s infinite; }}
  .status-speaking {{ background: rgba(52, 211, 153, 0.22); border-color: #34D399; color: #34D399; animation: pulse-green 1.4s infinite; }}
  .status-error {{ background: rgba(239, 68, 68, 0.22); border-color: #EF4444; color: #FCA5A5; }}
  @keyframes pulse-blue {{
    0% {{ box-shadow: 0 0 0 0 rgba(56, 189, 248, 0.4); }}
    70% {{ box-shadow: 0 0 0 7px rgba(56, 189, 248, 0); }}
    100% {{ box-shadow: 0 0 0 0 rgba(56, 189, 248, 0); }}
  }}
  @keyframes pulse-green {{
    0% {{ box-shadow: 0 0 0 0 rgba(52, 211, 153, 0.4); }}
    70% {{ box-shadow: 0 0 0 7px rgba(52, 211, 153, 0); }}
    100% {{ box-shadow: 0 0 0 0 rgba(52, 211, 153, 0); }}
  }}
  .canvas-box {{
    width: 100%;
    height: 36px;
    background: rgba(0, 0, 0, 0.35);
    border-radius: 8px;
    margin: 6px 0;
    overflow: hidden;
  }}
  canvas {{ width: 100%; height: 100%; display: block; }}
  .notice {{
    font-size: 0.74rem;
    line-height: 1.35;
    padding: 5px 8px;
    border-radius: 6px;
    margin-bottom: 6px;
    background: rgba(30, 41, 59, 0.7);
    border-left: 3px solid #64748B;
    color: #CBD5E1;
    min-height: 28px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }}
  .notice.warn {{ background: rgba(245, 158, 11, 0.12); border-left-color: #F59E0B; color: #FDE68A; }}
  .notice.err  {{ background: rgba(239, 68, 68, 0.12); border-left-color: #EF4444; color: #FCA5A5; }}
  .notice.ok   {{ background: rgba(16, 185, 129, 0.12); border-left-color: #10B981; color: #A7F3D0; }}
  .controls {{
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
    margin-top: 6px;
  }}
  button {{
    background: rgba(30, 41, 59, 0.9);
    border: 1px solid rgba(255, 255, 255, 0.14);
    color: #F8FAFC;
    padding: 6px 12px;
    border-radius: 8px;
    font-size: 0.79rem;
    font-weight: 600;
    cursor: pointer;
    transition: border-color 0.15s, background 0.15s;
  }}
  button:hover:not(:disabled) {{ background: rgba(51, 65, 85, 0.95); border-color: #38BDF8; }}
  button:disabled {{ opacity: 0.45; cursor: not-allowed; }}
  button.primary {{ background: #0284C7; border-color: #38BDF8; }}
  button.primary:hover:not(:disabled) {{ background: #0369A1; }}
  .settings {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-size: 0.73rem;
    color: #94A3B8;
    margin-top: 8px;
    gap: 10px;
    flex-wrap: wrap;
  }}
  input[type="range"] {{ accent-color: #38BDF8; cursor: pointer; width: 72px; }}
  .cap-badges {{ display: flex; gap: 6px; font-size: 0.69rem; margin-top: 6px; color: #94A3B8; }}
  .badge-dot {{ padding: 1px 6px; border-radius: 4px; background: rgba(255,255,255,0.06); }}
  .badge-ok {{ color: #6EE7B7; }}
  .badge-no {{ color: #FCA5A5; }}
  .badge-warn {{ color: #FCD34D; }}
</style>
</head>
<body>
  <div class="header">
    <div class="title-wrap">
      <span class="title">Voice Interview Console</span>
      <span class="lang-chip">{_esc(selected_language)} · {_esc(lang_code)}</span>
    </div>
    <span id="status-pill" class="status-pill">READY</span>
  </div>

  <div class="canvas-box"><canvas id="waveform"></canvas></div>

  <div id="notice-box" class="notice">Click "Speak Answer" to dictate your response or "Replay AI" to listen.</div>

  <div class="controls">
    <button id="btn-mic" class="primary" type="button">🎙️ Speak Answer</button>
    <button id="btn-replay" type="button">🔊 Replay AI</button>
    <button id="btn-stop" type="button">⏹️ Stop</button>
    <button id="btn-copy" type="button" style="display:none;">📋 Copy Transcript</button>
  </div>

  <div class="settings">
    <label style="display:flex;align-items:center;gap:5px;cursor:pointer;">
      <input type="checkbox" id="chk-auto" {"checked" if autoplay else ""}>
      <span>Auto-speak AI replies</span>
    </label>
    <div style="display:flex;align-items:center;gap:6px;">
      <span>Rate:</span>
      <input type="range" id="rng-speed" min="0.8" max="1.3" step="0.1" value="1.0">
      <span id="speed-val">1.0x</span>
    </div>
  </div>

  <div class="cap-badges">
    <span id="cap-stt" class="badge-dot">Mic STT: checking...</span>
    <span id="cap-tts" class="badge-dot">Speech TTS: checking...</span>
  </div>

<script>
  const rawReply = {escaped_reply};
  const currentSelectedLang = {js_lang_name};
  const targetTtsLocale = {js_lang_code};
  const shouldAutoplay = {js_autoplay};

  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const hasTTS = ('speechSynthesis' in window);

  let recognition = null;
  let isListening = false;
  let animId = null;
  let keepAliveTimer = null;
  let lastTranscript = "";

  const statusPill = document.getElementById('status-pill');
  const noticeBox = document.getElementById('notice-box');
  const btnMic = document.getElementById('btn-mic');
  const btnReplay = document.getElementById('btn-replay');
  const btnStop = document.getElementById('btn-stop');
  const btnCopy = document.getElementById('btn-copy');
  const chkAuto = document.getElementById('chk-auto');
  const rngSpeed = document.getElementById('rng-speed');
  const speedVal = document.getElementById('speed-val');
  const capStt = document.getElementById('cap-stt');
  const capTts = document.getElementById('cap-tts');
  const canvas = document.getElementById('waveform');
  const ctx = canvas.getContext('2d');

  rngSpeed.oninput = () => {{ speedVal.innerText = rngSpeed.value + "x"; }};

  function setNotice(msg, kind = "") {{
    noticeBox.innerText = msg;
    noticeBox.title = msg;
    noticeBox.className = "notice " + kind;
  }}

  function setStatus(label, cls = "") {{
    statusPill.innerText = label;
    statusPill.className = "status-pill " + cls;
  }}

  function resizeCanvas() {{
    canvas.width = canvas.parentElement.clientWidth || 300;
    canvas.height = canvas.parentElement.clientHeight || 36;
  }}
  window.addEventListener('resize', resizeCanvas);
  resizeCanvas();

  let phase = 0;
  function drawWaveform(active, color) {{
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.beginPath();
    ctx.moveTo(0, canvas.height / 2);
    const amp = active ? canvas.height * 0.36 : canvas.height * 0.05;
    for (let x = 0; x < canvas.width; x++) {{
      const y = canvas.height / 2 + Math.sin(x * 0.045 + phase) * amp * Math.sin((x / canvas.width) * Math.PI);
      ctx.lineTo(x, y);
    }}
    ctx.strokeStyle = color;
    ctx.lineWidth = 2;
    ctx.stroke();
    phase += active ? 0.16 : 0.025;
    animId = requestAnimationFrame(() => drawWaveform(active, color));
  }}
  drawWaveform(false, '#475569');

  function cleanForSpeech(text) {{
    if (!text) return "";
    return text
      .replace(/```[\\s\\S]*?```/g, "Code snippet omitted.")
      .replace(/`([^`]+)`/g, "$1")
      .replace(/#+\\s/g, "")
      .replace(/\\*\\*(.*?)\\*\\*/g, "$1")
      .replace(/\\*(.*?)\\*/g, "$1")
      .replace(/\\[.*?\\]\\((.*?)\\)/g, "$1")
      .replace(/[-•*]\\s+/g, "")
      .replace(/\\n+/g, " ")
      .trim();
  }}

  function splitIntoSentences(text) {{
    if (!text) return [];
    const matches = text.match(/[^।!?.\\n]+[।!?.\\n]*/g);
    return matches && matches.length > 0 ? matches.map(s => s.trim()).filter(Boolean) : [text];
  }}

  function findTargetVoice(locale) {{
    if (!hasTTS) return null;
    const voices = window.speechSynthesis.getVoices() || [];
    const prefix = locale.substring(0, 2).toLowerCase();
    return (
      voices.find(v => v.lang.toLowerCase() === locale.toLowerCase()) ||
      voices.find(v => v.lang.toLowerCase().startsWith(prefix)) ||
      voices.find(v => v.name.toLowerCase().includes(currentSelectedLang.toLowerCase())) ||
      null
    );
  }}

  function updateCapabilityBadges() {{
    const isSecure = window.isSecureContext !== false;
    if (!SR) {{
      capStt.innerText = "Mic STT: Not supported (use Chrome/Edge)";
      capStt.className = "badge-dot badge-no";
      btnMic.disabled = true;
      setNotice("Browser Speech Recognition unavailable. Use Chrome/Edge or type in the chat box below.", "warn");
    }} else if (!isSecure) {{
      capStt.innerText = "Mic STT: Requires HTTPS / localhost";
      capStt.className = "badge-dot badge-warn";
    }} else {{
      capStt.innerText = "Mic STT: Available";
      capStt.className = "badge-dot badge-ok";
    }}

    if (!hasTTS) {{
      capTts.innerText = "Speech TTS: Unavailable";
      capTts.className = "badge-dot badge-no";
      btnReplay.disabled = true;
    }} else {{
      const matched = findTargetVoice(targetTtsLocale);
      if (matched) {{
        capTts.innerText = "TTS Voice: " + matched.lang;
        capTts.className = "badge-dot badge-ok";
      }} else if (currentSelectedLang !== "English" && currentSelectedLang !== "Auto Detect") {{
        capTts.innerText = "TTS: No " + targetTtsLocale + " voice pack installed";
        capTts.className = "badge-dot badge-warn";
      }} else {{
        capTts.innerText = "TTS: Browser Default";
        capTts.className = "badge-dot badge-ok";
      }}
    }}
  }}

  function stopAllAudio() {{
    clearInterval(keepAliveTimer);
    if (recognition && isListening) {{
      try {{ recognition.stop(); }} catch (e) {{}}
    }}
    if (hasTTS) {{
      try {{ window.speechSynthesis.cancel(); }} catch (e) {{}}
    }}
    isListening = false;
    btnMic.innerText = "🎙️ Speak Answer";
    setStatus("READY", "");
    cancelAnimationFrame(animId);
    drawWaveform(false, '#475569');
  }}

  function speakFullReply(isAuto = false) {{
    if (!hasTTS) {{
      setNotice("Text-to-speech is not supported by this browser.", "warn");
      return;
    }}
    const cleaned = cleanForSpeech(rawReply);
    if (!cleaned) {{
      setNotice("No AI reply available to speak yet.", "warn");
      return;
    }}
    stopAllAudio();

    const chosenVoice = findTargetVoice(targetTtsLocale);
    if (!chosenVoice && currentSelectedLang !== "English" && currentSelectedLang !== "Auto Detect") {{
      setNotice("No " + currentSelectedLang + " (" + targetTtsLocale + ") voice installed in your OS/browser; attempting default synthesis.", "warn");
    }} else {{
      setNotice("Speaking AI reply in " + currentSelectedLang + "...", "ok");
    }}

    const chunks = splitIntoSentences(cleaned);
    let idx = 0;
    setStatus("SPEAKING", "status-speaking");
    cancelAnimationFrame(animId);
    drawWaveform(true, '#34D399');

    keepAliveTimer = setInterval(() => {{
      if (window.speechSynthesis.speaking) {{
        window.speechSynthesis.pause();
        window.speechSynthesis.resume();
      }}
    }}, 10000);

    function nextChunk() {{
      if (idx >= chunks.length) {{
        clearInterval(keepAliveTimer);
        setStatus("READY", "");
        cancelAnimationFrame(animId);
        drawWaveform(false, '#475569');
        return;
      }}
      const u = new SpeechSynthesisUtterance(chunks[idx]);
      u.lang = targetTtsLocale;
      u.rate = parseFloat(rngSpeed.value) || 1.0;
      if (chosenVoice) u.voice = chosenVoice;
      u.onend = () => {{ idx++; nextChunk(); }};
      u.onerror = (evt) => {{
        clearInterval(keepAliveTimer);
        if (evt.error === 'not-allowed' && isAuto) {{
          setNotice("Browser blocked autoplay audio. Click 'Replay AI' to listen.", "warn");
        }} else if (evt.error && evt.error !== 'interrupted' && evt.error !== 'canceled') {{
          setNotice("Speech playback error: " + evt.error + ". Click 'Replay AI' to retry.", "err");
        }}
        setStatus("READY", "");
        cancelAnimationFrame(animId);
        drawWaveform(false, '#475569');
      }};
      window.speechSynthesis.speak(u);
    }}
    nextChunk();
  }}

  function dispatchTranscript(text) {{
    lastTranscript = text;
    btnCopy.style.display = "inline-block";
    let sentViaUrl = false;
    try {{
      window.parent.postMessage({{ type: 'STREAMLIT_VOICE_TRANSCRIPT', text: text }}, '*');
    }} catch (e) {{}}
    try {{
      const pUrl = new URL(window.parent.location.href);
      pUrl.searchParams.set('voice_input', text);
      window.parent.location.href = pUrl.toString();
      sentViaUrl = true;
    }} catch (e) {{
      sentViaUrl = false;
    }}
    if (!sentViaUrl) {{
      setNotice('Captured: "' + text + '" — Click "Copy Transcript" and paste into the chat box below (iframe cross-origin restriction).', "warn");
    }} else {{
      setNotice('Sending transcript: "' + text + '"', "ok");
    }}
  }}

  function initSTT() {{
    if (!SR) return null;
    const sr = new SR();
    sr.continuous = false;
    sr.interimResults = true;
    sr.lang = targetTtsLocale;

    sr.onstart = () => {{
      isListening = true;
      btnMic.innerText = "🔴 Stop Listening";
      setStatus("LISTENING", "status-listening");
      setNotice("Listening in " + currentSelectedLang + "... speak clearly into your microphone.", "ok");
      cancelAnimationFrame(animId);
      drawWaveform(true, '#38BDF8');
    }};

    sr.onresult = (evt) => {{
      let interim = '';
      let finalText = '';
      for (let i = evt.resultIndex; i < evt.results.length; ++i) {{
        if (evt.results[i].isFinal) finalText += evt.results[i][0].transcript;
        else interim += evt.results[i][0].transcript;
      }}
      if (interim) setNotice('Hearing: "' + interim + '"', "");
      if (finalText.trim()) {{
        setStatus("CAPTURED", "status-speaking");
        dispatchTranscript(finalText.trim());
      }}
    }};

    sr.onerror = (evt) => {{
      const map = {{
        'not-allowed': 'Microphone permission denied. Allow microphone access in your browser site settings and retry.',
        'service-not-allowed': 'Speech recognition service blocked by browser policy. Type your answer in chat instead.',
        'audio-capture': 'No microphone detected. Check your audio input device and retry.',
        'network': 'Speech recognition network error. Check internet connection or type your answer in chat.',
        'no-speech': 'No speech detected. Click "Speak Answer" and speak closer to the mic.',
        'aborted': 'Listening stopped.',
      }};
      const msg = map[evt.error] || ('Voice error: ' + evt.error);
      setNotice(msg, evt.error === 'aborted' ? '' : 'err');
      setStatus(evt.error === 'aborted' ? 'READY' : 'VOICE ERROR', evt.error === 'aborted' ? '' : 'status-error');
      isListening = false;
      btnMic.innerText = "🎙️ Speak Answer";
      cancelAnimationFrame(animId);
      drawWaveform(false, '#475569');
    }};

    sr.onend = () => {{
      if (isListening) {{
        isListening = false;
        btnMic.innerText = "🎙️ Speak Answer";
        setStatus("READY", "");
        cancelAnimationFrame(animId);
        drawWaveform(false, '#475569');
      }}
    }};
    return sr;
  }}

  btnMic.onclick = () => {{
    if (isListening) {{ stopAllAudio(); return; }}
    if (hasTTS) window.speechSynthesis.cancel();
    if (!SR) {{
      setNotice("Speech recognition is not supported in this browser. Please use Chrome/Edge or type in chat.", "warn");
      return;
    }}
    if (!recognition) recognition = initSTT();
    try {{ recognition.start(); }} catch (e) {{
      setNotice("Could not start microphone: " + e.message, "err");
    }}
  }};

  btnReplay.onclick = () => speakFullReply(false);
  btnStop.onclick = () => {{ stopAllAudio(); setNotice("Audio stopped.", ""); }};
  btnCopy.onclick = async () => {{
    if (!lastTranscript) return;
    try {{
      await navigator.clipboard.writeText(lastTranscript);
      setNotice("Transcript copied! Paste it into the chat input box below and press Enter.", "ok");
    }} catch (e) {{
      setNotice("Select & copy manually: " + lastTranscript, "warn");
    }}
  }};

  if (hasTTS) {{
    window.speechSynthesis.getVoices();
    if (window.speechSynthesis.onvoiceschanged !== undefined) {{
      window.speechSynthesis.onvoiceschanged = updateCapabilityBadges;
    }}
  }}
  updateCapabilityBadges();
  setTimeout(updateCapabilityBadges, 400);

  if (shouldAutoplay && chkAuto.checked && rawReply) {{
    setTimeout(() => speakFullReply(true), 450);
  }}
</script>
</body>
</html>"""

    components.html(voice_html, height=height)
