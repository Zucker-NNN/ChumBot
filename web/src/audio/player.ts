export interface PlaybackItem {
  text: string;
  emotion: string;
  index: number;
  buffer: AudioBuffer;
  envelope: number[];
}

const ENVELOPE_MS = 20;

/**
 * Decodes MP3/OGG from the backend and plays clips strictly in order.
 * The same AudioBufferSourceNode clock drives the waveform level, so the CRT
 * line does not drift when the tab is busy.
 */
export class AudioPlayer {
  private ctx: AudioContext | null = null;
  private queue: PlaybackItem[] = [];
  private playing = false;
  private source: AudioBufferSourceNode | null = null;
  private current: PlaybackItem | null = null;
  private startTime = 0;
  private generation = 0;
  private decodeChain: Promise<void> = Promise.resolve();

  onStart?: (item: PlaybackItem) => void;
  onEnd?: (item: PlaybackItem) => void;
  onError?: (message: string) => void;

  private ensureContext(): AudioContext {
    if (!this.ctx) {
      const Ctor = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      this.ctx = new Ctor();
    }
    return this.ctx;
  }

  async resume(): Promise<void> {
    const ctx = this.ensureContext();
    if (ctx.state === 'suspended') {
      await ctx.resume();
    }
  }

  get speaking(): boolean {
    return this.playing && this.source !== null;
  }

  enqueue(base64: string, mime: string, text: string, emotion: string, index: number): void {
    this.decodeChain = this.decodeChain
      .then(async () => {
        const ctx = this.ensureContext();
        const buffer = await this.decode(ctx, base64, mime);
        const envelope = this.buildEnvelope(buffer);
        this.queue.push({ buffer, envelope, text, emotion, index });
        void this.drain();
      })
      .catch((error: unknown) => {
        console.warn('Audio decode failed', error);
        this.onError?.(`音频解码失败：${String(error)}`);
      });
  }

  private async decode(ctx: AudioContext, base64: string, _mime: string): Promise<AudioBuffer> {
    const binary = atob(base64);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) {
      bytes[i] = binary.charCodeAt(i);
    }
    const array = bytes.buffer.slice(0) as ArrayBuffer;
    return await ctx.decodeAudioData(array);
  }

  private buildEnvelope(buffer: AudioBuffer): number[] {
    const data = buffer.getChannelData(0);
    const windowSize = Math.max(1, Math.floor(buffer.sampleRate * (ENVELOPE_MS / 1000)));
    const envelope: number[] = [];
    for (let start = 0; start < data.length; start += windowSize) {
      let sum = 0;
      const end = Math.min(data.length, start + windowSize);
      for (let i = start; i < end; i += 1) {
        sum += data[i] * data[i];
      }
      envelope.push(Math.sqrt(sum / Math.max(1, end - start)));
    }
    const peak = Math.max(...envelope, 0.0001);
    return envelope.map((v) => Math.min(1, Math.pow(v / peak, 0.8)));
  }

  private async drain(): Promise<void> {
    if (this.playing) return;
    this.playing = true;
    const generation = this.generation;
    while (this.queue.length > 0) {
      const item = this.queue.shift();
      if (!item) break;
      if (generation !== this.generation) break;
      try {
        await this.play(item);
      } catch (error) {
        console.warn('Audio playback failed', error);
      }
    }
    if (generation === this.generation) {
      this.playing = false;
      this.current = null;
    }
  }

  private async play(item: PlaybackItem): Promise<void> {
    const ctx = this.ensureContext();
    if (ctx.state === 'suspended') {
      await ctx.resume().catch(() => undefined);
    }
    const source = ctx.createBufferSource();
    source.buffer = item.buffer;
    const gain = ctx.createGain();
    gain.gain.value = 1;
    source.connect(gain);
    gain.connect(ctx.destination);
    this.source = source;
    this.current = item;
    this.startTime = ctx.currentTime;
    this.onStart?.(item);
    await new Promise<void>((resolve) => {
      const done = () => {
        if (this.source === source) {
          this.source = null;
        }
        resolve();
      };
      source.onended = done;
      try {
        source.start();
      } catch {
        done();
      }
    });
    this.onEnd?.(item);
  }

  /** Current normalized audio level (0..1) for the CRT waveform. */
  getVolume(): number {
    if (!this.ctx || !this.source || !this.current) return 0;
    const elapsed = this.ctx.currentTime - this.startTime;
    if (elapsed < 0) return 0;
    const index = Math.floor(elapsed / (ENVELOPE_MS / 1000));
    if (index < 0 || index >= this.current.envelope.length) return 0;
    return this.current.envelope[index];
  }

  stopAll(): void {
    this.generation += 1;
    this.queue = [];
    if (this.source) {
      try {
        this.source.stop();
      } catch {
        // already stopped
      }
      this.source = null;
    }
    this.current = null;
    this.playing = false;
  }
}
