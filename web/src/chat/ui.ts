function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function formatContent(text: string): string {
  return escapeHtml(text).replace(/\*([^*\n]{1,120})\*/g, '<span class="action">*$1*</span>');
}

function clockLabel(): string {
  const now = new Date();
  return `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
}

interface AssistantLine {
  root: HTMLElement;
  text: HTMLElement;
  raw: string;
}

export class RetroChat {
  private container: HTMLElement;
  private character = '米莉';
  private current: AssistantLine | null = null;

  constructor(container: HTMLElement) {
    this.container = container;
  }

  setCharacter(name: string): void {
    this.character = name || '米莉';
  }

  clear(): void {
    this.container.innerHTML = '';
    this.current = null;
  }

  addMessage(role: 'user' | 'mili', content: string): void {
    const root = document.createElement('div');
    root.className = `retro-message ${role}`;
    const speaker = document.createElement('div');
    speaker.className = 'speaker';
    speaker.textContent = `${role === 'user' ? '你' : this.character} · ${clockLabel()}`;
    const text = document.createElement('div');
    text.className = 'text';
    text.innerHTML = formatContent(content);
    root.append(speaker, text);
    this.container.appendChild(root);
    this.scroll();
  }

  startAssistant(): void {
    this.cancelAssistant();
    const root = document.createElement('div');
    root.className = 'retro-message mili typing';
    const speaker = document.createElement('div');
    speaker.className = 'speaker';
    speaker.textContent = `${this.character} · ${clockLabel()}`;
    const text = document.createElement('div');
    text.className = 'text';
    root.append(speaker, text);
    this.container.appendChild(root);
    this.current = { root, text, raw: '' };
    this.scroll();
  }

  appendDelta(delta: string): void {
    if (!this.current) this.startAssistant();
    if (!this.current) return;
    this.current.raw += delta;
    this.current.text.innerHTML = formatContent(this.current.raw);
    this.scroll();
  }

  finishAssistant(text: string): void {
    if (!this.current) {
      if (text.trim()) this.addMessage('mili', text);
      return;
    }
    this.current.raw = text || this.current.raw;
    this.current.text.innerHTML = formatContent(this.current.raw);
    this.current.root.classList.remove('typing');
    this.current = null;
    this.scroll();
  }

  cancelAssistant(): void {
    if (!this.current) return;
    this.current.root.remove();
    this.current = null;
  }

  error(message: string): void {
    this.cancelAssistant();
    const root = document.createElement('div');
    root.className = 'retro-message mili error';
    const speaker = document.createElement('div');
    speaker.className = 'speaker';
    speaker.textContent = '系统';
    const text = document.createElement('div');
    text.className = 'text';
    text.textContent = message;
    root.append(speaker, text);
    this.container.appendChild(root);
    this.scroll();
  }

  note(message: string): void {
    const root = document.createElement('div');
    root.className = 'retro-note';
    root.textContent = message;
    this.container.appendChild(root);
    this.scroll();
  }

  private scroll(): void {
    this.container.scrollTop = this.container.scrollHeight;
  }
}
