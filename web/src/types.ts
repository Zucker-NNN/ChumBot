export interface CharacterSummary {
  id: string;
  name: string;
  description: string;
  personality: string;
  summary: string;
  tags: string[];
  avatar: string;
  greeting: string;
}

export interface EmotionState {
  affection: number;
  trust: number;
  valence: number;
  arousal: number;
  energy: number;
  stage: string;
  emotion: string;
}

export interface ChatMessage {
  id?: number;
  role: 'user' | 'assistant' | string;
  content: string;
  emotion?: string;
  created_at?: string;
}

export interface ModelInfo {
  name: string;
  url: string;
}

export interface PublicConfig {
  app: { title: string; language: string };
  llm: { active: string; model: string; type: string };
  voice: { tts: string; stt: string; auto_speak: boolean; edge_voice: string };
  emotion: { enabled: boolean };
  memory: { retrieval: string };
}

export interface SessionInfo {
  id: string;
  character_id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ServerEvent {
  type: string;
  state?: EmotionState;
  text?: string;
  delta?: string;
  emotion?: string;
  audio?: string;
  mime?: string;
  message?: string;
  index?: number;
  debug?: Record<string, unknown>;
  session?: SessionInfo;
  character?: CharacterSummary;
  characters?: CharacterSummary[];
  history?: ChatMessage[];
  config?: PublicConfig;
  models?: ModelInfo[];
  runtime?: { busy: boolean };
  cancelled?: boolean;
}

export interface ReadyPayload extends ServerEvent {
  type: 'ready';
  session: SessionInfo;
  character: CharacterSummary;
  characters: CharacterSummary[];
  history: ChatMessage[];
  config: PublicConfig;
  models: ModelInfo[];
}
