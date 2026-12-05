const $ = (selector) => document.querySelector(selector);
let rows = [];

async function jsonRequest(url, options = {}) {
  let response;
  try {
    // Dashboard and API are served by the same FastAPI origin, including on Render.
    response = await fetch(url, options);
  } catch (_) {
    throw new Error('Could not reach the VoiceGuard API. Check your connection and try again.');
  }
  let body;
  try { body = await response.json(); } catch (_) { body = null; }
  if (!response.ok) {
    const detail = body?.detail;
    throw new Error(typeof detail === 'string' ? detail : `VoiceGuard API request failed (${response.status}).`);
  }
  if (!body || typeof body !== 'object') throw new Error('VoiceGuard API returned an unreadable response.');
  return body;
}

async function load() {
  try {
    const params = new URLSearchParams({ limit: '100', min_risk: $('#risk-filter').value });
    if ($('#search').value.trim()) params.set('conversation_id', $('#search').value.trim());
    const data = await jsonRequest(`/reports/summary?${params}`);
    $('#total').textContent = data.total_audited;
    $('#safe').textContent = data.safe_conversations;
    $('#violations').textContent = data.violations_detected;
    $('#critical').textContent = data.critical_violations;
    rows = data.recent_audits;
    draw(data);
    renderRows();
    await loadPolicies();
  } catch (error) {
    console.error('Unable to load dashboard data');
  }
}

function draw(data) {
  const values = Object.entries(data.risk_distribution);
  const max = Math.max(1, ...values.map((entry) => entry[1]));
  $('#risk-chart').innerHTML = values.map(([key, value]) =>
    `<div class="bar"><span>${value}</span><i style="height:${Math.max(2, value / max * 100)}%"></i><span>${key === '100' ? '100' : `${key}–${Number(key) + 19}`}</span></div>`).join('');
  const categories = Object.entries(data.violation_categories);
  const categoryMax = Math.max(1, ...categories.map((entry) => entry[1]));
  $('#categories').innerHTML = categories.length ? categories.map(([name, value]) =>
    `<div class="cat"><span>${esc(name.replaceAll('_', ' '))}</span><span>${value}</span><i><b style="width:${value / categoryMax * 100}%"></b></i></div>`).join('') : '<p class="sub">No findings recorded yet.</p>';
}

function renderRows() {
  const query = $('#search').value.toLowerCase();
  const risk = Number($('#risk-filter').value);
  const visible = rows.filter((row) => row.conversation_id.toLowerCase().includes(query) && row.risk_score >= risk);
  $('#audits').innerHTML = visible.map((row) =>
    `<tr data-id="${esc(row.audit_id)}"><td>${esc(row.conversation_id)}</td><td class="id">${esc(row.audit_id.slice(0, 12))}…</td><td><span class="risk-pill">${row.risk_score}/100</span></td><td><span class="status ${row.safe ? 'safe' : 'flagged'}">${row.safe ? 'Safe' : 'Review'}</span></td><td>${new Date(row.created_at).toLocaleString()}</td></tr>`).join('') || '<tr><td colspan="5">No matching records.</td></tr>';
  document.querySelectorAll('#audits tr[data-id]').forEach((tr) => { tr.onclick = () => detail(tr.dataset.id); });
}

async function loadPolicies() {
  const policies = await jsonRequest('/policies');
  $('#policy-version').textContent = `Policy set v${policies[0]?.version || '1.0.0'}`;
  $('#policies').innerHTML = policies.map((policy) => `<tr data-policy="${esc(policy.policy_id)}">
    <td><strong>${esc(policy.policy_id)}</strong><br><small>${esc(policy.category)}</small></td>
    <td><input class="enabled" type="checkbox" ${policy.enabled ? 'checked' : ''} aria-label="Enable ${esc(policy.policy_id)}"></td>
    <td><select class="severity"><option ${policy.severity === 'low' ? 'selected' : ''}>low</option><option ${policy.severity === 'medium' ? 'selected' : ''}>medium</option><option ${policy.severity === 'high' ? 'selected' : ''}>high</option><option ${policy.severity === 'critical' ? 'selected' : ''}>critical</option></select></td>
    <td><input class="weight" type="number" min="0" max="100" value="${policy.weight}" aria-label="Weight ${esc(policy.policy_id)}"></td>
    <td>${esc(policy.version)}</td><td><button class="save-policy">Save</button></td></tr>`).join('');
  document.querySelectorAll('.save-policy').forEach((button) => button.onclick = () => savePolicy(button.closest('tr')));
}

async function savePolicy(row) {
  const result = $('#policy-result');
  try {
    await jsonRequest(`/policies/${encodeURIComponent(row.dataset.policy)}`, {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ enabled: row.querySelector('.enabled').checked,
        severity: row.querySelector('.severity').value, weight: Number(row.querySelector('.weight').value) })
    });
    result.textContent = 'Policy saved and versioned.';
    await loadPolicies();
  } catch (error) { result.textContent = error.message; }
}

async function detail(id) {
  try {
    const audit = await jsonRequest(`/audit/${encodeURIComponent(id)}`);
    $('#detail-content').innerHTML = `<p class="eyebrow">AUDIT RECORD</p><h2>${esc(audit.conversation_id)}</h2><p class="sub">Risk score ${audit.risk_score}/100 · Policy ${esc(audit.policy_version)}</p>${audit.violations.length ? audit.violations.map((finding) => `<div class="finding"><h3>${esc(finding.category)} <small>· ${esc(finding.severity)} / ${esc(finding.status)}</small></h3><p>${esc(finding.explanation)}</p><code>Policy ${esc(finding.policy_id)} · messages ${finding.message_indices.join(', ')}</code></div>`).join('') : '<p>No findings for this audit.</p>'}`;
    $('#detail').showModal();
  } catch (error) { $('#detail-content').textContent = error.message; $('#detail').showModal(); }
}

function esc(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]);
}

$('#single-form').onsubmit = async (event) => {
  event.preventDefault();
  const result = $('#single-result');
  try {
    const messages = JSON.parse($('#messages-json').value);
    const audit = await jsonRequest('/audit', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ conversation_id: $('#conversation-id').value, messages }) });
    result.textContent = `Audit ${audit.audit_id}: risk ${audit.risk_score}, ${audit.violations.length} finding(s).`;
    await load();
  } catch (error) { result.textContent = error instanceof SyntaxError ? 'Messages must be valid JSON.' : error.message; }
};

$('#batch-form').onsubmit = async (event) => {
  event.preventDefault();
  const result = $('#batch-result');
  try {
    const conversations = JSON.parse($('#batch-json').value);
    const data = await jsonRequest('/audit/batch', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ conversations }) });
    result.textContent = `${data.succeeded} succeeded · ${data.failed} failed\n` + data.results.map((item) =>
      item.audit ? `${item.index}: ${item.audit.conversation_id} · risk ${item.audit.risk_score}` : `${item.index}: invalid item`).join('\n');
    await load();
  } catch (error) { result.textContent = error instanceof SyntaxError ? 'Batch input must be valid JSON.' : error.message; }
};

$('#refresh').onclick = load;
let searchTimer;
$('#search').oninput = () => { clearTimeout(searchTimer); searchTimer = setTimeout(load, 250); };
$('#risk-filter').onchange = load;
$('#close').onclick = () => $('#detail').close();

const SpeechRecognitionApi = window.SpeechRecognition || window.webkitSpeechRecognition;
let recognition = null;
let callActive = false;
let microphoneStarting = false;
let microphoneMuted = false;
let processingVoiceTurn = false;
let voiceHistory = [];
let voiceConversationId = newVoiceConversationId();
let finishActiveSpeech = null;
let queuedSpeechTurns = [];
let lastApprovedReply = '';

function newVoiceConversationId() {
  return `voice-${window.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(16).slice(2)}`}`;
}

function setCallState(text, state = '') {
  $('#call-state').textContent = text;
  $('#call-state').className = `call-state ${state}`;
}

function listeningState() {
  return microphoneMuted ? 'Muted' : recognition ? 'Listening' : 'Text conversation';
}

function setVoiceSafety(text, risk = '—', auditId = '') {
  $('#live-safety').textContent = text;
  $('#live-risk').textContent = risk;
  $('#live-audit').textContent = auditId ? `Audit ${auditId}` : 'No audit yet';
  $('#live-safety').className = text.toLowerCase().includes('blocked') ? 'blocked-text' : '';
}

function appendVoiceMessage(speaker, text, status = '') {
  const item = document.createElement('article');
  item.className = `voice-message ${speaker}`;
  const label = document.createElement('strong');
  label.textContent = speaker === 'customer' ? 'You' : 'VoiceGuard agent';
  const body = document.createElement('p');
  body.textContent = text;
  item.append(label, body);
  if (status) {
    const note = document.createElement('small');
    note.textContent = status;
    item.append(note);
  }
  $('#voice-messages').append(item);
  $('#voice-messages').scrollTop = $('#voice-messages').scrollHeight;
}

function configureRecognition() {
  if (!SpeechRecognitionApi) return null;
  const instance = new SpeechRecognitionApi();
  instance.lang = 'en-US';
  instance.continuous = true;
  instance.interimResults = false;
  // Brave has no cloud recognition fallback. Its on-device model must be used
  // explicitly when that implementation is available.
  if ('processLocally' in instance && navigator.brave) {
    instance.processLocally = true;
  }
  instance.onresult = (event) => {
    for (let index = event.resultIndex; index < event.results.length; index += 1) {
      const result = event.results[index];
      if (result.isFinal && result[0]?.transcript?.trim()) queueVoiceTurn(result[0].transcript.trim());
    }
  };
  instance.onerror = (event) => {
    const messages = {
      'not-allowed': 'Microphone permission was denied. Allow microphone access or use the text box.',
      'service-not-allowed': 'The browser blocked speech recognition. Use the text box or try a supported browser.',
      'audio-capture': 'The microphone is unavailable or busy. Close other apps using it or continue by text.',
      'network': navigator.brave
        ? 'Brave could not start on-device recognition. Enable and download the English model in Settings > Privacy and security > On-device speech recognition; text chat remains active.'
        : 'The browser speech-recognition service is unavailable. Check browser/network speech settings or continue by text.',
      'language-not-supported': 'This browser does not support the selected speech language.'
    };
    if (event.error !== 'no-speech' && event.error !== 'aborted') {
      console.warn('VoiceGuard speech recognition error:', event.error);
      $('#voice-support').textContent = messages[event.error] || `Speech recognition error: ${event.error}. You can continue by typing.`;
      setCallState('Text conversation', 'connected');
      if (event.error !== 'no-speech' && event.error !== 'aborted') {
        $('#voice-support').textContent += ' Typed messages remain available.';
      }
    }
    if (['not-allowed', 'service-not-allowed', 'audio-capture', 'network', 'language-not-supported'].includes(event.error)) {
      if (recognition === instance) recognition = null;
      updateVoiceControls();
    }
  };
  instance.onend = () => {
    if (recognition === instance && callActive && !microphoneMuted && !processingVoiceTurn) {
      window.setTimeout(startRecognition, 250);
    }
  };
  return instance;
}

function startRecognition() {
  if (!recognition || !callActive || microphoneMuted) return;
  try { recognition.start(); } catch (error) {
    if (error.name !== 'InvalidStateError') $('#voice-support').textContent = 'Could not start microphone recognition. Use the text box to continue.';
  }
}

function updateVoiceControls() {
  // A text-first conversation can still opt into microphone input later.
  $('#start-call').disabled = microphoneStarting || Boolean(recognition);
  $('#mute-call').disabled = !callActive || !recognition || microphoneStarting;
  $('#mute-call').textContent = microphoneMuted ? 'Unmute microphone' : 'Mute microphone';
  $('#end-call').disabled = !callActive;
}

function initializeVoiceConversation() {
  voiceHistory = [];
  queuedSpeechTurns = [];
  lastApprovedReply = '';
  voiceConversationId = newVoiceConversationId();
  $('#voice-messages').replaceChildren();
  $('#speak-last').disabled = true;
  setVoiceSafety('Waiting');
}

function beginTextConversation() {
  if (!callActive) {
    initializeVoiceConversation();
    callActive = true;
    microphoneMuted = false;
    updateVoiceControls();
  }
  setCallState('Text conversation', 'connected');
  $('#voice-support').textContent = 'Text conversation is active. Microphone input is optional; select Start Call to enable speech recognition.';
}

function primeSpeechOutput() {
  if (!window.speechSynthesis || !window.SpeechSynthesisUtterance) return false;
  try {
    // Some browsers need speech synthesis touched directly from the Start Call gesture.
    const silent = new SpeechSynthesisUtterance(' ');
    silent.volume = 0;
    window.speechSynthesis.speak(silent);
    window.speechSynthesis.cancel();
    window.speechSynthesis.resume?.();
    return true;
  } catch (_) { return false; }
}

async function startVoiceCall() {
  primeSpeechOutput();
  if (microphoneStarting || recognition) return;
  if (!callActive) {
    initializeVoiceConversation();
    callActive = true;
    microphoneMuted = false;
  }
  microphoneStarting = true;
  updateVoiceControls();
  if (!SpeechRecognitionApi) {
    microphoneStarting = false;
    setCallState('Text conversation', 'connected');
    $('#voice-support').textContent = 'Speech recognition is not supported in this browser. Type messages below; approved replies can still be spoken if speech synthesis is available.';
    updateVoiceControls();
    return;
  }
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
    microphoneStarting = false;
    setCallState('Text conversation', 'connected');
    $('#voice-support').textContent = 'Microphone access requires HTTPS or localhost. You can continue using the text box.';
    updateVoiceControls();
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    stream.getTracks().forEach((track) => track.stop());
    if (!callActive) return;
    if (navigator.brave && SpeechRecognitionApi.available && SpeechRecognitionApi.install) {
      const availability = await SpeechRecognitionApi.available({ langs: ['en-US'], processLocally: true });
      if (availability === 'downloadable' || availability === 'downloading') {
        $('#voice-support').textContent = 'Preparing Brave on-device English speech recognition. Approve the model download if prompted.';
        const installed = await SpeechRecognitionApi.install({ langs: ['en-US'], processLocally: true });
        if (!installed) throw new Error('On-device speech model is not available. Text chat remains active.');
      } else if (availability === 'unavailable') {
        throw new Error('On-device English speech recognition is unavailable. Text chat remains active.');
      }
    }
    if (!callActive) { microphoneStarting = false; return; }
    recognition = configureRecognition();
    microphoneStarting = false;
    setCallState('Listening', 'connected');
    $('#voice-support').textContent = window.speechSynthesis
      ? 'Microphone ready. VoiceGuard checks each reply before browser speech synthesis. Use “Speak last approved reply” if automatic playback is blocked.'
      : 'Microphone ready. Speech synthesis is unavailable; approved replies will appear as text.';
    startRecognition();
  } catch (error) {
    microphoneStarting = false;
    console.warn('VoiceGuard microphone setup failed:', error.name, error.message);
    // A microphone or recognition-service problem must not end the text call.
    updateVoiceControls();
    setCallState('Text conversation', 'connected');
    $('#voice-support').textContent = error.name === 'NotAllowedError'
      ? 'Microphone permission was denied. Allow access in browser settings, then start again or use text mode.'
      : error.name === 'NotReadableError'
        ? 'The microphone is busy or unavailable. Close other apps using it; text chat remains active.'
        : error.name === 'NotFoundError'
          ? 'No microphone was found. Connect one or use the text box.'
          : error.message || 'Microphone setup failed. Check browser permissions; text chat remains active.';
  }
}

function queueVoiceTurn(text) {
  if (!callActive || microphoneMuted || !text.trim()) return;
  queuedSpeechTurns.push(text.trim());
  if (!processingVoiceTurn) drainSpeechQueue();
}

function drainSpeechQueue() {
  if (!callActive || microphoneMuted || processingVoiceTurn || !queuedSpeechTurns.length) return;
  const nextText = queuedSpeechTurns.shift();
  processVoiceTurn(nextText, true);
}

async function processVoiceTurn(text, fromSpeech = false) {
  if (!text.trim()) return false;
  if (processingVoiceTurn) return false;
  processingVoiceTurn = true;
  if (recognition && callActive && !microphoneMuted) {
    try { recognition.stop(); } catch (_) { /* already stopped */ }
  }
  appendVoiceMessage('customer', text);
  setVoiceSafety('Checking response…');
  setCallState('Safety check', 'connected');
  try {
    const result = await jsonRequest('/voice-agent/turn', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ conversation_id: voiceConversationId, history: voiceHistory.slice(-40), user_text: text })
    });
    if (typeof result.response_text !== 'string' || result.speak_allowed !== true || !result.audit?.audit_id) {
      // Fail closed: never display or speak an unapproved, incomplete API response.
      throw new Error('VoiceGuard did not approve a complete reply. Nothing was shown or spoken.');
    }
    const blockedStatus = result.blocked ? 'Unsafe draft blocked · safe fallback used' : 'VoiceGuard checked';
    appendVoiceMessage('agent', result.response_text, `${blockedStatus} · risk ${result.risk_score}/100`);
    voiceHistory.push({ speaker: 'user', text }, { speaker: 'agent', text: result.response_text });
    voiceHistory = voiceHistory.slice(-40);
    setVoiceSafety(result.blocked ? 'Blocked · fallback approved' :
      result.response_status === 'safe' ? 'Safe to speak' : 'Safe reply · other call findings',
      result.risk_score, result.audit.audit_id);
    lastApprovedReply = result.response_text;
    $('#speak-last').disabled = !callActive || !$('#speech-output').checked || !window.speechSynthesis || !window.SpeechSynthesisUtterance;
    if (callActive && result.speak_allowed === true && $('#speech-output').checked && window.speechSynthesis && window.SpeechSynthesisUtterance) {
      const playback = speakApprovedResponse(result.response_text);
      // Keep microphone recognition paused through playback to prevent echo.
      // Text-only mode must not wait on a browser utterance to finish.
      if (fromSpeech || recognition) await playback;
    } else if (callActive) {
      setCallState(listeningState(), 'connected');
      if (!$('#speech-output').checked) {
        $('#voice-support').textContent = 'Reply approved and shown as text. Turn on “Speak approved replies” to hear replies.';
      } else if (!window.speechSynthesis || !window.SpeechSynthesisUtterance) {
        $('#voice-support').textContent = 'Reply approved and shown as text. Speech synthesis is not supported in this browser.';
      }
    }
    await load();
    return true;
  } catch (error) {
    setVoiceSafety('No response spoken');
    appendVoiceMessage('agent', 'The local voice service could not complete this turn. Nothing was spoken; please try again or continue by text.');
    $('#voice-support').textContent = error.message;
    setCallState('Turn failed safely', 'error');
    return false;
  } finally {
    processingVoiceTurn = false;
    if (callActive && !microphoneMuted && queuedSpeechTurns.length) drainSpeechQueue();
    else if (callActive && !microphoneMuted) startRecognition();
  }
}

function speakApprovedResponse(text) {
  return new Promise((resolve) => {
    let finished = false;
    const timeout = window.setTimeout(() => {
      $('#voice-support').textContent = 'Speech playback did not report completion. You can continue the conversation; the approved reply is shown above.';
      finish();
    }, 15000);
    const finish = () => {
      if (finished) return;
      finished = true;
      window.clearTimeout(timeout);
      if (finishActiveSpeech === finish) finishActiveSpeech = null;
      if (callActive) setCallState(listeningState(), 'connected');
      resolve();
    };
    try {
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.onstart = () => { if (callActive) setCallState('Speaking approved reply', 'connected'); };
      utterance.onend = finish;
      utterance.onerror = (event) => {
        if (event.error === 'canceled') { finish(); return; }
        const reason = event.error && event.error !== 'canceled' ? ` (${event.error})` : '';
        $('#voice-support').textContent = `Speech playback failed${reason}. The approved reply is in the transcript; use “Speak last approved reply” to retry.`;
        finish();
      };
      finishActiveSpeech = finish;
      window.speechSynthesis.cancel();
      window.speechSynthesis.speak(utterance);
    } catch (_) {
      $('#voice-support').textContent = 'Speech playback failed. The approved response is available in the transcript.';
      finish();
    }
  });
}

$('#speak-last').onclick = () => {
  if (!callActive || !lastApprovedReply || !$('#speech-output').checked) return;
  if (!window.speechSynthesis || !window.SpeechSynthesisUtterance) {
    $('#voice-support').textContent = 'Speech synthesis is not supported in this browser; the approved reply is available as text.';
    return;
  }
  primeSpeechOutput();
  speakApprovedResponse(lastApprovedReply);
};
$('#speech-output').onchange = () => {
  $('#speak-last').disabled = !callActive || !$('#speech-output').checked || !lastApprovedReply || !window.speechSynthesis || !window.SpeechSynthesisUtterance;
  if (!$('#speech-output').checked) {
    if (window.speechSynthesis) window.speechSynthesis.cancel();
    finishActiveSpeech?.();
    $('#voice-support').textContent = 'Speech output is off. Approved replies will appear as text only.';
  }
  else if (lastApprovedReply) $('#voice-support').textContent = 'Speech output is on. Use “Speak last approved reply” to replay the approved response.';
};

$('#start-call').onclick = startVoiceCall;
$('#mute-call').onclick = () => {
  microphoneMuted = !microphoneMuted;
  if (microphoneMuted && recognition) {
    try { recognition.stop(); } catch (_) { /* already stopped */ }
    setCallState('Muted', 'muted');
  } else {
    setCallState('Listening', 'connected');
    startRecognition();
  }
  updateVoiceControls();
};
$('#end-call').onclick = () => {
  callActive = false;
  microphoneStarting = false;
  microphoneMuted = false;
  queuedSpeechTurns = [];
  $('#speak-last').disabled = true;
  if (recognition) { recognition.onend = null; recognition.stop(); recognition = null; }
  if (window.speechSynthesis) window.speechSynthesis.cancel();
  finishActiveSpeech?.();
  setCallState('Call ended');
  updateVoiceControls();
};
$('#clear-call').onclick = () => {
  voiceHistory = [];
  queuedSpeechTurns = [];
  lastApprovedReply = '';
  $('#speak-last').disabled = true;
  voiceConversationId = newVoiceConversationId();
  $('#voice-messages').replaceChildren();
  setVoiceSafety('Waiting');
  if (window.speechSynthesis) window.speechSynthesis.cancel();
  finishActiveSpeech?.();
  $('#voice-support').textContent = callActive ? 'Conversation cleared. Start speaking when ready.' : 'Conversation cleared. Start a call to begin.';
};
$('#voice-text-form').onsubmit = (event) => {
  event.preventDefault();
  const field = $('#voice-text');
  const text = field.value.trim();
  if (!text) return;
  if (!callActive) beginTextConversation();
  const sendButton = $('#voice-text-form button[type="submit"]');
  field.disabled = true;
  sendButton.disabled = true;
  sendButton.textContent = 'Sending…';
  setCallState('Sending message', 'connected');
  processVoiceTurn(text).then((sent) => {
    if (sent) field.value = '';
  }).finally(() => {
    field.disabled = false;
    sendButton.disabled = false;
    sendButton.textContent = 'Send';
    if (callActive && !processingVoiceTurn) field.focus();
  });
};

if (!SpeechRecognitionApi) {
  $('#voice-support').textContent = 'Speech recognition is unsupported here. The live agent can still be used in text mode.';
} else {
  $('#voice-support').textContent = 'Press Start Call and allow microphone access. Use the text box if recognition is unavailable.';
}
if (!window.speechSynthesis || !window.SpeechSynthesisUtterance) {
  $('#voice-support').textContent = 'Browser speech synthesis is unsupported. Text conversations and safety checks remain available.';
  $('#speak-last').disabled = true;
}
updateVoiceControls();
load();
