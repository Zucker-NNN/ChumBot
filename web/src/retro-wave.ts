export type WaveState = 'idle' | 'thinking' | 'speaking';

const EMOTION_COLORS: Record<string, string> = {
  joy: '#d9a09a',
  happy: '#d9a09a',
  love: '#d9a09a',
  affection: '#d9a09a',
  caring: '#b7c1a4',
  relaxed: '#a9bfae',
  neutral: '#8fb29c',
  sadness: '#8fa3b2',
  anger: '#c27a6e',
  surprise: '#d8b579',
  fear: '#b79bb5',
};

/** A single, living audio line. No bars, no particles, no neon. */
export class RetroWave {
  private canvas: HTMLCanvasElement;
  private ctx: CanvasRenderingContext2D;
  private dpr = Math.min(window.devicePixelRatio || 1, 2);
  private state: WaveState = 'idle';
  private level = 0;
  private targetLevel = 0;
  private pulseValue = 0;
  private color = '#8fb29c';
  private t = 0;
  private frame = 0;
  private disposed = false;

  constructor(canvas: HTMLCanvasElement) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d')!;
    window.addEventListener('resize', this.resize);
    this.resize();
    this.animate();
  }

  setState(state: WaveState): void {
    this.state = state;
  }

  setLevel(level: number): void {
    this.targetLevel = Math.max(0, Math.min(1, level));
  }

  setEmotion(label: string | undefined): void {
    this.color = EMOTION_COLORS[(label || 'neutral').toLowerCase()] || EMOTION_COLORS.neutral;
  }

  pulse(): void {
    this.pulseValue = Math.min(1.2, this.pulseValue + 0.75);
  }

  private resize = (): void => {
    const rect = this.canvas.getBoundingClientRect();
    const width = Math.max(120, rect.width || this.canvas.clientWidth || 320);
    const height = Math.max(80, rect.height || this.canvas.clientHeight || 180);
    this.canvas.width = Math.floor(width * this.dpr);
    this.canvas.height = Math.floor(height * this.dpr);
    this.ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
  };

  private animate = (): void => {
    if (this.disposed) return;
    this.frame = requestAnimationFrame(this.animate);
    this.t += 0.016;
    this.level += (this.targetLevel - this.level) * 0.22;
    this.pulseValue *= 0.94;

    const ctx = this.ctx;
    const w = this.canvas.width / this.dpr;
    const h = this.canvas.height / this.dpr;
    const mid = h / 2;
    ctx.clearRect(0, 0, w, h);

    // fine instrument grid
    ctx.strokeStyle = 'rgba(143, 178, 156, 0.14)';
    ctx.lineWidth = 1;
    for (let y = 0; y < h; y += 18) {
      ctx.beginPath();
      ctx.moveTo(0, y + 0.5);
      ctx.lineTo(w, y + 0.5);
      ctx.stroke();
    }
    for (let x = 0; x < w; x += 36) {
      ctx.beginPath();
      ctx.moveTo(x + 0.5, 0);
      ctx.lineTo(x + 0.5, h);
      ctx.stroke();
    }
    ctx.strokeStyle = 'rgba(216, 181, 121, 0.28)';
    ctx.beginPath();
    ctx.moveTo(0, mid + 0.5);
    ctx.lineTo(w, mid + 0.5);
    ctx.stroke();

    const base =
      this.state === 'thinking' ? 5.5 :
      this.state === 'speaking' ? 7 + this.level * 24 :
      2.2;
    const amp = base + this.pulseValue * 8;
    const speed = this.state === 'thinking' ? 2.3 : this.state === 'speaking' ? 1.7 : 0.9;

    const trace = (offset: number, alpha: number) => {
      ctx.beginPath();
      for (let x = 0; x <= w; x += 2) {
        const p = x / w;
        const y =
          mid +
          Math.sin(p * 9.2 + this.t * speed) * amp * 0.55 +
          Math.sin(p * 19.5 - this.t * speed * 1.35) * amp * 0.25 +
          Math.sin(p * 35 + this.t * 3.1) * amp * 0.12 +
          offset;
        if (x === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.globalAlpha = alpha;
      ctx.strokeStyle = this.color;
      ctx.lineWidth = offset === 0 ? 2.2 : 1;
      ctx.lineJoin = 'round';
      ctx.stroke();
      ctx.globalAlpha = 1;
    };

    trace(-2, 0.18);
    trace(0, 0.95);
    trace(2, 0.25);

    // little end caps
    ctx.fillStyle = this.color;
    ctx.globalAlpha = 0.6;
    ctx.fillRect(0, mid - 7, 2, 14);
    ctx.fillRect(w - 2, mid - 7, 2, 14);
    ctx.globalAlpha = 1;
  };

  dispose(): void {
    this.disposed = true;
    cancelAnimationFrame(this.frame);
    window.removeEventListener('resize', this.resize);
  }
}
