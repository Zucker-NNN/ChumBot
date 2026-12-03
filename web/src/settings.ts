type Json = Record<string, any>;

const $ = <T extends HTMLElement>(id: string): T => document.getElementById(id) as T;

const TTS_LABELS: Record<string, string> = {
  auto: '自动（Edge → Piper/eSpeak/gTTS → 浏览器）',
  edge: 'Edge-TTS',
  piper: 'Piper 本地神经语音（推荐离线）',
  espeak: 'eSpeak（离线）',
  gtts: 'gTTS（Google）',
  openai: 'OpenAI 兼容 TTS',
  browser: '浏览器 SpeechSynthesis',
  none: '关闭语音',
};

function val(id: string): string {
  return ($<HTMLInputElement>(id)?.value || '').trim();
}
function num(id: string, fallback = 0): number {
  const value = Number(val(id));
  return Number.isFinite(value) ? value : fallback;
}
function checked(id: string): boolean {
  return Boolean($<HTMLInputElement>(id)?.checked);
}
function setValue(id: string, value: unknown): void {
  const el = $<HTMLInputElement>(id);
  if (el) el.value = value === null || value === undefined ? '' : String(value);
}
function setChecked(id: string, value: unknown): void {
  const el = $<HTMLInputElement>(id);
  if (el) el.checked = Boolean(value);
}
function status(id: string, message: string, kind: 'ok' | 'error' | '' = ''): void {
  const el = $(id);
  if (!el) return;
  el.textContent = message;
  el.className = `settings-status ${kind}`.trim();
}
function el<K extends keyof HTMLElementTagNameMap>(tag: K, text?: string): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  return node;
}

export class SettingsPanel {
  private dialog = $<HTMLDialogElement>('settings-dialog');
  private data: Json | null = null;
  private activeProvider = 'mock';

  constructor() {
    $('settings-button').addEventListener('click', () => void this.open());
    $('settings-close').addEventListener('click', () => this.dialog.close());
    $('settings-save').addEventListener('click', () => void this.save());
    $('set-llm-provider').addEventListener('change', () => this.onProviderChange());
    $('set-tts-mode').addEventListener('change', () => this.onTTSChange());
    $('set-char-active').addEventListener('change', () => this.onCharacterChange());
    $('set-llm-test').addEventListener('click', () => void this.testLLM());
    $('set-tts-test').addEventListener('click', () => void this.testTTS());
    $('voice-pack-refresh').addEventListener('click', () => void this.loadVoicePacks());
    for (const tab of Array.from(document.querySelectorAll<HTMLButtonElement>('.settings-tab'))) {
      tab.addEventListener('click', () => this.switchTab(tab.dataset.tab || 'llm'));
    }
    this.dialog.addEventListener('click', (event) => {
      if (event.target === this.dialog) this.dialog.close();
    });
  }

  private switchTab(name: string): void {
    for (const tab of Array.from(document.querySelectorAll<HTMLButtonElement>('.settings-tab'))) {
      tab.classList.toggle('active', tab.dataset.tab === name);
    }
    for (const page of Array.from(document.querySelectorAll<HTMLElement>('.settings-page'))) {
      page.classList.toggle('active', page.dataset.page === name);
    }
  }

  async open(): Promise<void> {
    status('settings-status', '加载中…');
    try {
      const response = await fetch('/api/settings');
      if (!response.ok) throw new Error(await response.text());
      this.data = (await response.json()) as Json;
      this.activeProvider = this.data.llm.active || 'mock';
      this.fill();
      this.dialog.showModal();
      await this.loadVoicePacks();
      status('settings-status', '');
    } catch (error) {
      status('settings-status', `加载失败：${String(error)}`, 'error');
      this.dialog.showModal();
    }
  }

  private fill(): void {
    const data = this.data;
    if (!data) return;

    // --- LLM ---------------------------------------------------------
    const providerSelect = $<HTMLSelectElement>('set-llm-provider');
    providerSelect.innerHTML = '';
    for (const name of Object.keys(data.llm.providers || {})) {
      const option = el('option', name);
      option.value = name;
      providerSelect.appendChild(option);
    }
    if (!Array.from(providerSelect.options).some((o) => o.value === this.activeProvider)) {
      const option = el('option', this.activeProvider);
      option.value = this.activeProvider;
      providerSelect.appendChild(option);
    }
    providerSelect.value = this.activeProvider;
    this.fillProvider(this.activeProvider);

    // --- character ---------------------------------------------------
    const cards = data.character.cards || [];
    const activeSelect = $<HTMLSelectElement>('set-char-active');
    const cardSelect = $<HTMLSelectElement>('set-char-card');
    activeSelect.innerHTML = '';
    cardSelect.innerHTML = '';
    for (const card of cards) {
      const opt = el('option', card.name || card.id);
      opt.value = card.id;
      activeSelect.appendChild(opt);
      const cardOpt = el('option', card.card_path || card.id);
      cardOpt.value = card.card_path || '';
      cardSelect.appendChild(cardOpt);
    }
    activeSelect.value = data.character.active || '';
    cardSelect.value = data.character.card || '';

    setValue('set-user-name', data.prompt.user_name);
    setValue('set-user-persona', data.prompt.user_persona);
    setValue('set-style', data.prompt.style_prompt);
    setValue('set-max-response', data.prompt.max_response_tokens);

    // --- voice -------------------------------------------------------
    const ttsMode = $<HTMLSelectElement>('set-tts-mode');
    ttsMode.innerHTML = '';
    for (const [value, label] of Object.entries(TTS_LABELS)) {
      const opt = el('option', label);
      opt.value = value;
      ttsMode.appendChild(opt);
    }
    ttsMode.value = data.voice.tts || 'auto';
    $<HTMLSelectElement>('set-stt').value = data.voice.stt || 'browser';
    const edgeVoice = $<HTMLSelectElement>('set-edge-voice');
    if (data.voice.edge_voice && !Array.from(edgeVoice.options).some((o) => o.value === data.voice.edge_voice)) {
      const opt = el('option', data.voice.edge_voice);
      opt.value = data.voice.edge_voice;
      edgeVoice.appendChild(opt);
    }
    edgeVoice.value = data.voice.edge_voice || 'zh-CN-XiaoxiaoNeural';
    const espeakVoice = $<HTMLSelectElement>('set-espeak-voice');
    if (data.voice.espeak_voice && !Array.from(espeakVoice.options).some((o) => o.value === data.voice.espeak_voice)) {
      const opt = el('option', data.voice.espeak_voice);
      opt.value = data.voice.espeak_voice;
      espeakVoice.appendChild(opt);
    }
    espeakVoice.value = data.voice.espeak_voice || 'cmn';
    setValue('set-gtts-lang', data.voice.gtts_lang || 'zh-CN');
    const rate = $<HTMLSelectElement>('set-edge-rate');
    if (data.voice.rate && !Array.from(rate.options).some((o) => o.value === data.voice.rate)) {
      const opt = el('option', data.voice.rate);
      opt.value = data.voice.rate;
      rate.appendChild(opt);
    }
    rate.value = data.voice.rate || '+0%';
    const pitch = $<HTMLSelectElement>('set-edge-pitch');
    if (data.voice.pitch && !Array.from(pitch.options).some((o) => o.value === data.voice.pitch)) {
      const opt = el('option', data.voice.pitch);
      opt.value = data.voice.pitch;
      pitch.appendChild(opt);
    }
    pitch.value = data.voice.pitch || '+0Hz';
    setValue('set-piper-length', data.voice.piper_length_scale ?? 1.0);
    setValue('set-piper-voice', data.voice.piper_voice || '');
    setChecked('set-auto-speak', data.voice.auto_speak);
    setValue('set-openai-base', data.voice.openai?.base_url);
    setValue('set-openai-model', data.voice.openai?.model);
    setValue('set-openai-voice', data.voice.openai?.voice);
    $<HTMLInputElement>('set-openai-key').placeholder = data.voice.openai?.has_api_key
      ? '已配置（留空不修改）'
      : '未配置（可选）';
    this.onTTSChange();

    // --- memory / lorebook -------------------------------------------
    setValue('set-recent', data.memory.recent_turns);
    setValue('set-context', data.memory.context_tokens);
    setValue('set-summary-every', data.memory.summary_every);
    setValue('set-summary-max', data.memory.summary_max_tokens);
    $<HTMLSelectElement>('set-retrieval').value = data.memory.retrieval || 'fts5';
    setValue('set-retrieval-limit', data.memory.retrieval_limit);
    const loreSelect = $<HTMLSelectElement>('set-lorebook');
    loreSelect.innerHTML = '';
    const noLore = el('option', '不使用世界书');
    noLore.value = '';
    loreSelect.appendChild(noLore);
    for (const item of data.lorebook.available || []) {
      const opt = el('option', item.id);
      opt.value = item.path;
      loreSelect.appendChild(opt);
    }
    if (data.lorebook.active && !Array.from(loreSelect.options).some((o) => o.value === data.lorebook.active)) {
      const opt = el('option', data.lorebook.active);
      opt.value = data.lorebook.active;
      loreSelect.appendChild(opt);
    }
    loreSelect.value = data.lorebook.active || '';
    setValue('set-scan-depth', data.lorebook.scan_depth);
    setValue('set-lore-budget', data.lorebook.budget_tokens);
    setChecked('set-recursive', data.lorebook.recursive);
    setValue('set-max-recursion', data.lorebook.max_recursion);

    // --- emotion ------------------------------------------------------
    setChecked('set-emo-enabled', data.emotion.enabled);
    setValue('set-aff-start', data.emotion.affection_start);
    setValue('set-trust-start', data.emotion.trust_start);
    setValue('set-max-delta', data.emotion.max_delta_per_turn);
    setValue('set-daily-decay', data.emotion.daily_decay);

    // --- app ----------------------------------------------------------
    setValue('set-host', data.app.host);
    setValue('set-port', data.app.port);
    setValue('set-title', data.app.title);
    setValue('set-language', data.app.language);
  }

  private fillProvider(name: string): void {
    const provider = this.data?.llm.providers?.[name] || {};
    setValue('set-llm-base', provider.base_url);
    setValue('set-llm-model', provider.model);
    setValue('set-llm-temp', provider.temperature ?? 0.8);
    setValue('set-llm-max', provider.max_tokens ?? 512);
    setValue('set-llm-timeout', provider.timeout ?? 60);
    const keyInput = $<HTMLInputElement>('set-llm-key');
    keyInput.value = '';
    keyInput.placeholder = provider.has_api_key ? '已配置（留空不修改）' : '未配置';
    const hint = $('set-llm-key-hint');
    if (name === 'mock') {
      hint.textContent = 'Mock 模式不需要 API Key，适合离线演示。';
    } else if (name === 'ollama') {
      hint.textContent = 'Ollama 默认不需要 Key；Base URL 通常是 http://127.0.0.1:11434/v1。';
    } else {
      hint.textContent = `Key 会写入 .env（${name === 'deepseek' ? 'DEEPSEEK_API_KEY' : 'OPENAI_API_KEY'}），不会写进 YAML。`;
    }
  }

  private onProviderChange(): void {
    this.activeProvider = $<HTMLSelectElement>('set-llm-provider').value;
    this.fillProvider(this.activeProvider);
  }

  private onCharacterChange(): void {
    const id = $<HTMLSelectElement>('set-char-active').value;
    const card = (this.data?.character.cards || []).find((item: Json) => item.id === id);
    if (card?.card_path) $<HTMLSelectElement>('set-char-card').value = card.card_path;
  }

  private onTTSChange(): void {
    const mode = $<HTMLSelectElement>('set-tts-mode').value;
    const details = document.querySelector<HTMLDetailsElement>('.settings-details');
    if (details) details.open = mode === 'openai';
  }

  private async loadVoicePacks(): Promise<void> {
    const box = $('voice-packs');
    box.textContent = '加载中…';
    try {
      const response = await fetch('/api/voice-packs');
      if (!response.ok) throw new Error(await response.text());
      const data = (await response.json()) as Json;
      this.renderVoicePacks(data.packs || []);
      this.fillPiperVoices(data.installed || []);
    } catch (error) {
      box.textContent = `语音包列表加载失败：${String(error)}`;
    }
  }

  private fillPiperVoices(installed: string[]): void {
    const select = $<HTMLSelectElement>('set-piper-voice');
    const current = this.data?.voice?.piper_voice || select.value || '';
    select.innerHTML = '';
    if (!installed.length) {
      const option = el('option', '尚未安装 Piper 语音包');
      option.value = '';
      select.appendChild(option);
      return;
    }
    for (const id of installed) {
      const option = el('option', id);
      option.value = id;
      select.appendChild(option);
    }
    if (current && !installed.includes(current)) {
      const option = el('option', `${current}（未安装）`);
      option.value = current;
      select.appendChild(option);
    }
    select.value = current && installed.includes(current) ? current : installed[0];
  }

  private renderVoicePacks(packs: Json[]): void {
    const box = $('voice-packs');
    box.innerHTML = '';
    for (const pack of packs) {
      const card = document.createElement('div');
      card.className = 'voice-pack-card';
      const top = document.createElement('div');
      top.className = 'voice-pack-title';
      const name = document.createElement('strong');
      name.textContent = pack.name;
      top.appendChild(name);
      if (pack.recommended) {
        const badge = document.createElement('span');
        badge.className = 'voice-pack-badge';
        badge.textContent = '推荐';
        top.appendChild(badge);
      }
      const statusBadge = document.createElement('span');
      statusBadge.className = 'voice-pack-status';
      statusBadge.textContent = pack.installed ? '已安装' : pack.downloadable ? `${pack.size_mb} MB` : '需手动/在线';
      top.appendChild(statusBadge);
      card.appendChild(top);

      const desc = document.createElement('p');
      desc.className = 'voice-pack-desc';
      desc.textContent = pack.description;
      card.appendChild(desc);

      const actions = document.createElement('div');
      actions.className = 'voice-pack-actions';
      if (pack.installed) {
        const use = document.createElement('button');
        use.type = 'button';
        use.className = 'chip';
        use.textContent = '使用此语音包';
        use.addEventListener('click', () => {
          $<HTMLSelectElement>('set-tts-mode').value = 'piper';
          this.fillPiperVoices([pack.id]);
          $<HTMLSelectElement>('set-piper-voice').value = pack.id;
          status('set-tts-status', '已选择 Piper，请点击「保存并应用」。', 'ok');
        });
        actions.appendChild(use);
      } else if (pack.downloadable) {
        const download = document.createElement('button');
        download.type = 'button';
        download.className = 'chip chip-accent';
        download.textContent = '下载并安装';
        download.addEventListener('click', () => void this.installVoicePack(pack.id, download));
        actions.appendChild(download);
      }
      const manual = document.createElement('details');
      manual.className = 'voice-pack-manual';
      const summary = document.createElement('summary');
      summary.textContent = pack.downloadable ? '下载失败/手动导入方式' : '查看使用/导入方式';
      manual.appendChild(summary);
      const pre = document.createElement('pre');
      pre.textContent = pack.manual;
      manual.appendChild(pre);
      card.appendChild(actions);
      card.appendChild(manual);
      box.appendChild(card);
    }
  }

  private async installVoicePack(packId: string, button: HTMLButtonElement): Promise<void> {
    button.disabled = true;
    button.textContent = '下载中…';
    status('set-tts-status', '开始下载语音包…');
    try {
      const response = await fetch(`/api/voice-packs/${encodeURIComponent(packId)}/install`, { method: 'POST' });
      const start = await response.json();
      if (!response.ok) throw new Error(start.detail || '启动下载失败');
      let done = false;
      for (let i = 0; i < 600; i += 1) {
        await new Promise((resolve) => window.setTimeout(resolve, 800));
        const statusResponse = await fetch(`/api/voice-packs/${encodeURIComponent(packId)}/status`);
        const job = await statusResponse.json();
        button.textContent = job.status === 'downloading' ? `下载中 ${job.progress || 0}%` : '下载中…';
        status('set-tts-status', job.message || '下载中…');
        if (job.status === 'installed') {
          done = true;
          break;
        }
        if (job.status === 'error') {
          throw new Error(job.message || '下载失败');
        }
      }
      if (!done) throw new Error('下载超时');
      status('set-tts-status', '语音包安装完成，请点击「使用此语音包」。', 'ok');
      await this.loadVoicePacks();
    } catch (error) {
      button.disabled = false;
      button.textContent = '重试下载';
      status('set-tts-status', `下载失败：${String(error)}。可展开下方手动导入方式。`, 'error');
      await this.loadVoicePacks();
    }
  }

  private collect(): Json {
    const data = this.data || {};
    const provider = this.activeProvider;
    const providerInfo = data.llm?.providers?.[provider] || {};
    const apiKeys: Record<string, string> = {};
    const key = val('set-llm-key');
    if (key) {
      if (provider === 'deepseek') apiKeys.DEEPSEEK_API_KEY = key;
      if (provider === 'openai_compatible') apiKeys.OPENAI_API_KEY = key;
    }
    const ttsKey = val('set-openai-key');
    if (ttsKey) apiKeys.OPENAI_API_KEY = ttsKey;

    return {
      llm: {
        active: provider,
        providers: {
          [provider]: {
            type: providerInfo.type || (provider === 'mock' ? 'mock' : 'openai'),
            base_url: val('set-llm-base'),
            model: val('set-llm-model'),
            temperature: num('set-llm-temp', 0.8),
            max_tokens: num('set-llm-max', 512),
            timeout: num('set-llm-timeout', 60),
          },
        },
      },
      api_keys: apiKeys,
      character: {
        active: $<HTMLSelectElement>('set-char-active').value,
        card: $<HTMLSelectElement>('set-char-card').value,
      },
      prompt: {
        user_name: val('set-user-name'),
        user_persona: val('set-user-persona'),
        style_prompt: val('set-style'),
        max_response_tokens: num('set-max-response', 512),
      },
      memory: {
        recent_turns: num('set-recent', 12),
        context_tokens: num('set-context', 8192),
        summary_every: num('set-summary-every', 20),
        summary_max_tokens: num('set-summary-max', 220),
        retrieval: $<HTMLSelectElement>('set-retrieval').value,
        retrieval_limit: num('set-retrieval-limit', 3),
      },
      lorebook: {
        active: $<HTMLSelectElement>('set-lorebook').value,
        scan_depth: num('set-scan-depth', 8),
        budget_tokens: num('set-lore-budget', 1200),
        recursive: checked('set-recursive'),
        max_recursion: num('set-max-recursion', 2),
      },
      emotion: {
        enabled: checked('set-emo-enabled'),
        affection_start: num('set-aff-start', 20),
        trust_start: num('set-trust-start', 10),
        max_delta_per_turn: num('set-max-delta', 3),
        daily_decay: num('set-daily-decay', 1),
      },
      voice: {
        tts: $<HTMLSelectElement>('set-tts-mode').value,
        edge_voice: $<HTMLSelectElement>('set-edge-voice').value,
        rate: $<HTMLSelectElement>('set-edge-rate').value,
        pitch: $<HTMLSelectElement>('set-edge-pitch').value,
        volume: data.voice?.volume || '+0%',
        gtts_lang: val('set-gtts-lang'),
        espeak_voice: $<HTMLSelectElement>('set-espeak-voice').value,
        piper_voice: $<HTMLSelectElement>('set-piper-voice').value,
        piper_length_scale: num('set-piper-length', 1.0),
        piper_noise_scale: data.voice?.piper_noise_scale ?? 0.667,
        piper_noise_w_scale: data.voice?.piper_noise_w_scale ?? 0.8,
        piper_speaker: data.voice?.piper_speaker ?? 0,
        openai: {
          base_url: val('set-openai-base'),
          model: val('set-openai-model'),
          voice: val('set-openai-voice'),
          timeout: data.voice?.openai?.timeout || 30,
        },
        cache_max_files: data.voice?.cache_max_files || 200,
        stt: $<HTMLSelectElement>('set-stt').value,
        auto_speak: checked('set-auto-speak'),
      },
      app: {
        host: val('set-host'),
        port: num('set-port', 8000),
        title: val('set-title'),
        language: val('set-language'),
      },
    };
  }

  private async save(): Promise<void> {
    status('settings-status', '保存中…');
    try {
      const response = await fetch('/api/settings', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(this.collect()),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || '保存失败');
      status('settings-status', '已保存，正在重新加载…', 'ok');
      if (result.restart_required) {
        window.setTimeout(() => {
          alert('监听地址/端口需要重启后端进程才能生效。页面将刷新，其他设置已应用。');
          window.location.reload();
        }, 500);
      } else {
        window.setTimeout(() => window.location.reload(), 700);
      }
    } catch (error) {
      status('settings-status', `保存失败：${String(error)}`, 'error');
    }
  }

  private async testLLM(): Promise<void> {
    status('set-llm-status', '测试中（使用已保存配置）…');
    try {
      const response = await fetch('/api/settings/test-llm', { method: 'POST' });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || '测试失败');
      status('set-llm-status', `连接成功：${result.model} → ${result.reply}`, 'ok');
    } catch (error) {
      status('set-llm-status', `连接失败：${String(error)}`, 'error');
    }
  }

  private async testTTS(): Promise<void> {
    status('set-tts-status', '合成中（使用已保存配置）…');
    try {
      const response = await fetch('/api/settings/test-tts', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ text: '你好，我是米莉。这是一段语音测试。' }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || 'TTS 测试失败');
      const audio = new Audio(`data:${result.mime};base64,${result.audio}`);
      await audio.play();
      status('set-tts-status', `播放中（${(result.providers || []).join(' → ')}）`, 'ok');
    } catch (error) {
      status('set-tts-status', `测试失败：${String(error)}`, 'error');
    }
  }
}
