import type { ServerEvent } from './types';

export interface HelloPayload {
  type: 'hello';
  session_id: string | null;
  character_id: string | null;
}

interface SocketOptions {
  getHello: () => HelloPayload;
  onEvent: (event: ServerEvent) => void;
  onStatus: (status: string, connected: boolean) => void;
}

export class CompanionSocket {
  private ws: WebSocket | null = null;
  private readonly options: SocketOptions;
  private closed = false;
  private retry = 0;
  private timer: number | null = null;

  constructor(options: SocketOptions) {
    this.options = options;
  }

  connect(): void {
    this.closed = false;
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const url = `${protocol}//${window.location.host}/ws`;
    this.options.onStatus('连接中…', false);
    let ws: WebSocket;
    try {
      ws = new WebSocket(url);
    } catch (error) {
      this.scheduleReconnect();
      return;
    }
    this.ws = ws;

    ws.onopen = () => {
      this.retry = 0;
      this.options.onStatus('已连接', true);
      ws.send(JSON.stringify(this.options.getHello()));
    };

    ws.onmessage = (message) => {
      try {
        const event = JSON.parse(message.data as string) as ServerEvent;
        this.options.onEvent(event);
      } catch (error) {
        console.warn('Bad WS message', error);
      }
    };

    ws.onerror = () => {
      this.options.onStatus('连接异常', false);
    };

    ws.onclose = () => {
      this.ws = null;
      if (this.closed) return;
      this.options.onStatus('连接断开，正在重连…', false);
      this.scheduleReconnect();
    };
  }

  private scheduleReconnect(): void {
    if (this.closed || this.timer !== null) return;
    this.retry += 1;
    const delay = Math.min(8000, 800 * 2 ** Math.min(this.retry, 4));
    this.timer = window.setTimeout(() => {
      this.timer = null;
      this.connect();
    }, delay);
  }

  send(payload: Record<string, unknown>): boolean {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return false;
    this.ws.send(JSON.stringify(payload));
    return true;
  }

  get open(): boolean {
    return this.ws?.readyState === WebSocket.OPEN;
  }

  close(): void {
    this.closed = true;
    if (this.timer !== null) {
      window.clearTimeout(this.timer);
      this.timer = null;
    }
    this.ws?.close();
    this.ws = null;
  }
}
