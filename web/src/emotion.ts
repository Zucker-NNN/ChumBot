import type { EmotionState } from './types';

const CN_LABEL: Record<string, string> = {
  joy: '开心',
  happy: '开心',
  amusement: '愉悦',
  love: '喜欢',
  affection: '亲昵',
  caring: '关心',
  gratitude: '感激',
  admiration: '欣赏',
  excitement: '兴奋',
  pride: '骄傲',
  optimism: '期待',
  relief: '安心',
  surprise: '惊讶',
  curiosity: '好奇',
  confusion: '困惑',
  sadness: '难过',
  grief: '悲伤',
  disappointment: '失望',
  remorse: '后悔',
  loneliness: '孤独',
  anger: '生气',
  annoyance: '烦躁',
  disapproval: '不满',
  disgust: '厌恶',
  fear: '害怕',
  nervousness: '紧张',
  embarrassment: '害羞',
  desire: '渴望',
  realization: '恍然',
  approval: '认同',
  neutral: '平静',
};

export function emotionLabel(emotion: string | undefined): string {
  return CN_LABEL[(emotion || 'neutral').toLowerCase()] || '平静';
}

export function moodLabel(state: EmotionState | undefined): string {
  if (!state) return '心情：平静';
  const mood =
    state.valence > 0.45 ? '愉悦' :
    state.valence > 0.15 ? '轻松' :
    state.valence < -0.4 ? '低落' :
    state.valence < -0.15 ? '有些不安' : '平静';
  return `心情：${mood}`;
}

export function moodColor(state: EmotionState | undefined): string {
  if (!state) return '#9cc9ff';
  if (state.valence > 0.15) return '#f0b7a4';
  if (state.valence < -0.15) return '#8ea6d8';
  return '#9cc9ff';
}
