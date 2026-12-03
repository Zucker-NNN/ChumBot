import './style.css';
import { CompanionSocket } from './api';
import { AudioPlayer } from './audio/player';
import { RetroChat } from './chat/ui';
import { moodColor, moodLabel } from './emotion';
import { SettingsPanel } from './settings';
import type { CharacterSummary, EmotionState, ReadyPayload, ServerEvent } from './types';
import { RetroWave } from './retro-wave';

const $ = <T extends HTMLElement>(id: string): T => document.getElementById(id) as T;

const ui = {
  messages: $<HTMLDivElement>('messages'),
  input: $<HTMLTextAreaElement>('text-input'),
  send: $<HTMLButtonElement>('send-button'),
  mic: $<HTMLButtonElement>('mic-button'),
  interrupt: $<HTMLButtonElement>('interrupt-button'),
  characterSelect: $<HTMLSelectElement>('character-select'),
  characterName: $<HTMLElement>('character-name'),
  characterStage: $<HTMLElement>('character-stage'),
  affectionValue: $<HTMLElement>('affection-value'),
  affectionBar: $<HTMLElement>('affection-bar'),
  trustValue: $<HTMLElement>('trust-value'),
  trustBar: $<HTMLElement>('trust-bar'),
  moodDot: $<HTMLElement>('mood-dot'),
  moodText: $<HTMLElement>('mood-text'),
  connection: $<HTMLElement>('connection-status'),
  provider: $<HTMLElement>('provider-badge'),
  waveState: $<HTMLElement>('wave-state'),
  enableAudio: $<HTMLButtonElement>('enable-audio'),
  newSession: $<HTMLButtonElement>('new-session'),
  boot: $<HTMLElement>('boot'),
  toast: $<HTMLElement>('toast'),
  window: $<HTMLElement>('mac-window'),
  title: $<HTMLElement>('window-title'),
  clock: $<HTMLElement>('menu-clock'),
  desktopIcons: $<HTMLElement>('desktop-icons'),
  helpDialog: $<HTMLDialogElement>('help-dialog'),
};

const chat = new RetroChat(ui.messages);
const audio = new AudioPlayer();
const wave = new RetroWave($<HTMLCanvasElement>('wave-canvas'));
const settingsPanel = new SettingsPanel();

let ready: ReadyPayload | null = null;
let sessionId = localStorage.getItem('ac11_session');
let characterId = localStorage.getItem('ac11_character');
let busy = false;
let toastTimer: number | null = null;
let fallbackSpeechCount = 0;
let currentEmotion = 'neutral';

// ---------------------------------------------------------------------------
// utilities
// ---------------------------------------------------------------------------
function toast(message: string, isError = false): void {
  ui.toast.textContent = message;
  ui.toast.classList.remove('hidden', 'error');
  if (isError) ui.toast.classList.add('error');
  if (toastTimer !== null) window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => ui.toast.classList.add('hidden'), 4200);
}

function hideBoot(): void {
  if (ui.boot.classList.contains('done')) return;
  ui.boot.classList.add('done');
  window.setTimeout(() => ui.boot.remove(), 500);
}

function setBusy(value: boolean): void {
  busy = value;
  ui.send.disabled = value;
  ui.input.disabled = value;
  ui.interrupt.classList.toggle('hidden', !value);
  if (!value && !audio.speaking && fallbackSpeechCount === 0) {
    wave.setState('idle');
    ui.waveState.textContent = '待机 · 呼吸';
  }
}

function buildSegments(container: HTMLElement): HTMLElement[] {
  container.innerHTML = '';
  const spans: HTMLElement[] = [];
  for (let i = 0; i < 12; i += 1) {
    const span = document.createElement('span');
    container.appendChild(span);
    spans.push(span);
  }
  return spans;
}
const affectionSegments = buildSegments(ui.affectionBar);
const trustSegments = buildSegments(ui.trustBar);

function paintSegments(segments: HTMLElement[], value: number): void {
  const on = Math.round((Math.max(0, Math.min(100, value)) / 100) * segments.length);
  segments.forEach((segment, index) => segment.classList.toggle('on', index < on));
}

function renderState(state: EmotionState | undefined): void {
  if (!state) return;
  paintSegments(affectionSegments, state.affection);
  paintSegments(trustSegments, state.trust);
  ui.affectionValue.textContent = state.affection.toFixed(0);
  ui.trustValue.textContent = state.trust.toFixed(0);
  ui.characterStage.textContent = `关系 · ${state.stage}`;
  ui.moodText.textContent = moodLabel(state);
  const color = moodColor(state);
  ui.moodDot.style.background = color;
  currentEmotion = state.emotion || 'neutral';
  wave.setEmotion(currentEmotion);
}

function renderCharacter(character: CharacterSummary): void {
  ui.characterName.textContent = character.name;
  ui.title.textContent = `${character.name} — 对话`;
  document.title = `${character.name} · Macintosh 对话`;
  chat.setCharacter(character.name);
}

function populateCharacters(characters: CharacterSummary[], activeId: string): void {
  ui.characterSelect.innerHTML = '';
  for (const character of characters) {
    const option = document.createElement('option');
    option.value = character.id;
    option.textContent = character.name;
    if (character.id === activeId) option.selected = true;
    ui.characterSelect.appendChild(option);
  }
}

async function loadBrowserVoices(): Promise<SpeechSynthesisVoice[]> {
  return new Promise((resolve) => {
    const existing = window.speechSynthesis?.getVoices?.() || [];
    if (existing.length) return resolve(existing);
    let done = false;
    const finish = () => {
      if (done) return;
      done = true;
      window.speechSynthesis.onvoiceschanged = null;
      resolve(window.speechSynthesis?.getVoices?.() || []);
    };
    window.speechSynthesis.onvoiceschanged = finish;
    window.setTimeout(finish, 900);
  });
}

async function speechFallback(text: string): Promise<void> {
  if (!('speechSynthesis' in window)) return;
  const spoken = text.replace(/\*[^*]{1,80}\*/g, '').replace(/\[[^\]]{1,20}\]/g, '').trim();
  if (!spoken) return;
  const hasCjk = /[\u3400-\u9fff]/.test(spoken);
  const voices = await loadBrowserVoices();
  const zh = voices.find((voice) => voice.lang.toLowerCase().startsWith('zh'));
  if (hasCjk && !zh) {
    toast('系统没有中文语音，已跳过浏览器朗读。请在控制面板里下载 Piper 语音包，或安装中文系统语音。', true);
    wave.setState('idle');
    return;
  }
  const utterance = new SpeechSynthesisUtterance(spoken);
  utterance.lang = zh?.lang || 'zh-CN';
  utterance.rate = 1.02;
  utterance.pitch = 1.05;
  if (zh) utterance.voice = zh;
  fallbackSpeechCount += 1;
  wave.setState('speaking');
  utterance.onend = () => {
    fallbackSpeechCount = Math.max(0, fallbackSpeechCount - 1);
    if (fallbackSpeechCount === 0 && !busy) wave.setState('idle');
  };
  utterance.onerror = () => {
    fallbackSpeechCount = Math.max(0, fallbackSpeechCount - 1);
    if (fallbackSpeechCount === 0 && !busy) wave.setState('idle');
  };
  window.speechSynthesis.speak(utterance);
}

// ---------------------------------------------------------------------------
// WebSocket
// ---------------------------------------------------------------------------
function handleReady(event: ReadyPayload): void {
  ready = event;
  const sessionChanged = event.session.id !== sessionId;
  sessionId = event.session.id;
  characterId = event.character.id;
  localStorage.setItem('ac11_session', sessionId);
  localStorage.setItem('ac11_character', characterId);

  renderCharacter(event.character);
  populateCharacters(event.characters, event.character.id);
  renderState(event.state);
  ui.provider.textContent = `${event.config.llm.active} · ${event.config.llm.model}`;

  chat.clear();
  for (const message of event.history) {
    if (message.role === 'user' || message.role === 'assistant') {
      chat.addMessage(message.role === 'user' ? 'user' : 'mili', message.content);
    }
  }
  if (!event.history.length && event.character.greeting) {
    chat.addMessage('mili', event.character.greeting);
  }
  setBusy(Boolean(event.runtime?.busy));
  wave.setState('idle');
  hideBoot();
  if (sessionChanged) toast(`已连接：${event.character.name}`);
}

function handleEvent(event: ServerEvent): void {
  switch (event.type) {
    case 'ready':
      handleReady(event as ReadyPayload);
      break;
    case 'assistant_start':
      if (event.state) renderState(event.state);
      chat.startAssistant();
      setBusy(true);
      wave.setState('thinking');
      ui.waveState.textContent = '正在想…';
      break;
    case 'assistant_delta':
      if (event.delta) chat.appendDelta(event.delta);
      wave.setState('thinking');
      break;
    case 'sentence':
      if (event.emotion) {
        currentEmotion = event.emotion;
        wave.setEmotion(event.emotion);
      }
      wave.pulse();
      ui.waveState.textContent = '正在回答…';
      if (ready?.config.voice.tts === 'browser' && ready.config.voice.auto_speak && event.text) {
        void speechFallback(event.text);
      }
      break;
    case 'audio':
      if (event.audio) {
        audio.enqueue(
          event.audio,
          event.mime || 'audio/mpeg',
          event.text || '',
          event.emotion || currentEmotion,
          event.index ?? 0,
        );
        wave.setState('speaking');
        ui.waveState.textContent = '声音 / 输出';
        if (event.emotion) {
          currentEmotion = event.emotion;
          wave.setEmotion(event.emotion);
        }
      }
      break;
    case 'tts_fallback':
      if (event.text) void speechFallback(event.text);
      break;
    case 'state':
      renderState(event.state);
      break;
    case 'done':
      chat.finishAssistant(event.text || '');
      if (event.state) renderState(event.state);
      if (event.emotion) wave.setEmotion(event.emotion);
      setBusy(false);
      if (audio.speaking || fallbackSpeechCount > 0) {
        wave.setState('speaking');
        ui.waveState.textContent = '声音 / 输出';
      } else {
        ui.waveState.textContent = '待机 · 呼吸';
        window.setTimeout(() => {
          if (!audio.speaking && fallbackSpeechCount === 0) wave.setState('idle');
        }, 500);
      }
      break;
    case 'interrupted':
      chat.cancelAssistant();
      chat.note(event.message || '已打断。');
      audio.stopAll();
      fallbackSpeechCount = 0;
      window.speechSynthesis?.cancel();
      wave.setState('idle');
      ui.waveState.textContent = '待机 · 呼吸';
      setBusy(false);
      break;
    case 'error': {
      const message = event.message || '发生未知错误';
      chat.error(message);
      if (!message.includes('还在进行中')) setBusy(false);
      toast(message, true);
      break;
    }
    case 'interrupt_ack':
    case 'pong':
      break;
    case 'asr_final':
      if (event.text) ui.input.value = event.text;
      break;
    default:
      break;
  }
}

const socket = new CompanionSocket({
  getHello: () => ({ type: 'hello', session_id: sessionId, character_id: characterId }),
  onEvent: handleEvent,
  onStatus: (status, connected) => {
    ui.connection.textContent = status;
    ui.connection.style.color = connected ? 'var(--olive)' : 'var(--ink-soft)';
  },
});

// ---------------------------------------------------------------------------
// actions
// ---------------------------------------------------------------------------
function sendText(raw?: string): void {
  const text = (raw ?? ui.input.value).trim();
  if (!text || busy) return;
  if (!socket.open) {
    toast('连接尚未建立，请稍等…', true);
    return;
  }
  void audio.resume();
  chat.addMessage('user', text);
  socket.send({ type: 'user_text', text });
  ui.input.value = '';
  autoResize();
  setBusy(true);
  wave.setState('thinking');
  ui.waveState.textContent = '正在想…';
}

function autoResize(): void {
  ui.input.style.height = 'auto';
  ui.input.style.height = `${Math.min(110, ui.input.scrollHeight)}px`;
}

ui.send.addEventListener('click', () => sendText());
ui.input.addEventListener('input', autoResize);
ui.input.addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault();
    sendText();
  }
});

ui.interrupt.addEventListener('click', () => {
  socket.send({ type: 'interrupt' });
  audio.stopAll();
  fallbackSpeechCount = 0;
  window.speechSynthesis?.cancel();
  wave.setState('idle');
  ui.waveState.textContent = '待机 · 呼吸';
});

ui.characterSelect.addEventListener('change', () => {
  const next = ui.characterSelect.value;
  if (!next) return;
  if (busy) ui.interrupt.click();
  characterId = next;
  localStorage.setItem('ac11_character', next);
  socket.send({ type: 'set_character', character_id: next });
  chat.note('正在切换角色…');
});

ui.newSession.addEventListener('click', () => {
  if (busy) ui.interrupt.click();
  localStorage.removeItem('ac11_session');
  sessionId = null;
  socket.send({ type: 'hello', session_id: null, character_id: characterId });
  chat.clear();
  wave.setState('idle');
  toast('正在开启新对话…');
});

ui.enableAudio.addEventListener('click', async () => {
  await audio.resume();
  ui.enableAudio.classList.add('hidden');
  toast('声音已启用');
  window.speechSynthesis?.getVoices();
});

$('menu-settings').addEventListener('click', () => void settingsPanel.open());
$('menu-about').addEventListener('click', () => ui.helpDialog.showModal());
$('close-help').addEventListener('click', () => ui.helpDialog.close());

$('close-window').addEventListener('click', () => {
  ui.window.classList.add('minimized');
  ui.desktopIcons.classList.remove('hidden');
});
$('reopen-window').addEventListener('click', () => {
  ui.window.classList.remove('minimized');
  ui.desktopIcons.classList.add('hidden');
});
$('zoom-window').addEventListener('click', () => {
  ui.window.classList.toggle('zoomed');
  window.setTimeout(() => window.dispatchEvent(new Event('resize')), 60);
});

// ---------------------------------------------------------------------------
// microphone
// ---------------------------------------------------------------------------
interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  maxAlternatives: number;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}
interface SpeechRecognitionEventLike {
  resultIndex: number;
  results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }>;
}
type SpeechRecognitionCtor = new () => SpeechRecognitionLike;
const SpeechRecognitionImpl: SpeechRecognitionCtor | undefined =
  (window as unknown as { SpeechRecognition?: SpeechRecognitionCtor }).SpeechRecognition ||
  (window as unknown as { webkitSpeechRecognition?: SpeechRecognitionCtor }).webkitSpeechRecognition;
let recognition: SpeechRecognitionLike | null = null;
let listening = false;

function stopListening(): void {
  listening = false;
  ui.mic.classList.remove('listening');
  recognition?.stop();
}

ui.mic.addEventListener('click', () => {
  if (!SpeechRecognitionImpl) {
    toast('当前浏览器不支持语音识别，请使用 Chrome/Edge，或直接输入文字。', true);
    return;
  }
  if (listening) {
    stopListening();
    return;
  }
  void audio.resume();
  recognition = new SpeechRecognitionImpl();
  recognition.lang = ready?.config.app.language === 'en' ? 'en-US' : 'zh-CN';
  recognition.interimResults = true;
  recognition.continuous = false;
  recognition.maxAlternatives = 1;
  recognition.onresult = (event) => {
    let interim = '';
    let finalText = '';
    for (let i = event.resultIndex; i < event.results.length; i += 1) {
      const result = event.results[i];
      const transcript = result[0]?.transcript || '';
      if (result.isFinal) finalText += transcript;
      else interim += transcript;
    }
    if (interim) {
      ui.input.value = interim;
      autoResize();
    }
    if (finalText.trim()) {
      ui.input.value = finalText.trim();
      autoResize();
      sendText(finalText.trim());
      stopListening();
    }
  };
  recognition.onerror = (event) => {
    toast(`语音识别失败：${event.error}`, true);
    stopListening();
  };
  recognition.onend = () => {
    listening = false;
    ui.mic.classList.remove('listening');
  };
  listening = true;
  ui.mic.classList.add('listening');
  try {
    recognition.start();
  } catch (error) {
    toast(`无法启动麦克风：${String(error)}`, true);
    stopListening();
  }
});

// ---------------------------------------------------------------------------
// audio / clock / boot
// ---------------------------------------------------------------------------
audio.onStart = () => {
  wave.setState('speaking');
  ui.waveState.textContent = '声音 / 输出';
};
audio.onEnd = () => {
  if (!busy && fallbackSpeechCount === 0) {
    wave.setState('idle');
    ui.waveState.textContent = '待机 · 呼吸';
  }
};
audio.onError = (message) => toast(message, true);

function frame(): void {
  wave.setLevel(audio.getVolume());
  if (audio.speaking) wave.setState('speaking');
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);

function updateClock(): void {
  const now = new Date();
  ui.clock.textContent = `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
}
updateClock();
window.setInterval(updateClock, 20_000);

window.addEventListener('beforeunload', () => {
  socket.close();
  audio.stopAll();
  wave.dispose();
});

setBusy(false);
socket.connect();
window.setTimeout(() => {
  if (ui.boot.isConnected) {
    hideBoot();
    toast('连接较慢，请检查 1.1 后端是否运行在 8001 端口。', true);
  }
}, 9000);
