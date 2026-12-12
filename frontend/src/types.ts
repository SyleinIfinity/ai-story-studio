export type Studio = 'story' | 'audio' | 'visual'
export type Agent = 'codex' | 'agy' | 'mock'
export interface Ref {
  id: string
  title: string
}
export interface Project {
  id: string
  title: string
  kind: 'OneShot' | 'Series'
  language: string
  chapters: Ref[]
}
export interface PhraseDirection {
  text: string
  emotion?: string
  intensity?: number
  narrative_purpose?: string
  emphasis?: string[]
  delivery?: string
  cue?: '' | 'cười' | 'thở dài' | 'hắng giọng'
  cue_isolated?: boolean
  speaking_rate?: number
  pause_before_ms?: number
  pause_after_ms?: number
  gain_db?: number
  temperature?: number | null
  top_p?: number | null
  top_k?: number | null
  repetition_penalty?: number | null
  seed?: number | null
  timbre?: '' | 'dark_presence' | 'intimate'
}
export interface VoiceDirection {
  emotion: string
  intensity: number
  narrative_purpose: string
  delivery: string
  emphasis: string[]
  cue: '' | 'cười' | 'thở dài' | 'hắng giọng'
  cue_isolated: boolean
  speaking_rate: number
  pause_before_ms: number
  pause_after_ms: number | null
  gain_db: number
  voice_reference: string
  phoneme_overrides: Record<string, string>
  takes: number
  selected_take: number | null
  temperature: number | null
  top_p: number | null
  top_k: number | null
  repetition_penalty: number | null
  timbre: '' | 'dark_presence' | 'intimate'
  phrases: PhraseDirection[]
}
export interface AnimationProfile {
  version: string
  method: 'sprite_expression' | 'character_sprite' | 'procedural_benchmark_only'
  forbid_procedural_fallback: boolean
  enable_blink: boolean
  enable_micro_expression: boolean
  enable_camera_shift_breathing: boolean
  mouth_sprite_dir: string
  style_id: string
}
export interface Line {
  id: string
  kind: 'narration' | 'dialogue'
  speaker: string
  actual_speaker?: string
  apparent_speaker?: string
  listener?: string
  dialogue_source?:
    | ''
    | 'narration'
    | 'on_screen_dialogue'
    | 'off_screen_dialogue'
    | 'internal_thought'
    | 'supernatural_impersonation'
    | 'illusory_visual_performance'
  text: string
  emotion: string
  pause_before_ms?: number
  pause_ms: number
  direction?: VoiceDirection | null
}
export interface Segment extends Ref {
  stage: string
  manuscript: string
  beats?: { id: string; purpose: string; line_ids: string[] }[]
  lines: Line[]
  visual_cues: string
  audio_cues: string
  characters: string[]
  backgrounds: string[]
}
export interface Profile {
  id: string
  name: string
  aliases: string[]
  traits: Record<string, string>
  state: Record<string, string>
  references: string[]
}
export interface Clip {
  manual_timing?: boolean
  caption_source?: string
  caption_uncertain?: boolean
  subtitle_position?: 'top' | 'middle' | 'bottom'
  transition?: 'none' | 'crossfade'
  transition_ms?: number
  keyframes?: { time_ms: number; zoom: number; x: number; y: number }[]
  id: string
  track: string
  asset_id: string
  segment_id: string
  line_id: string
  shot_id: string
  start_ms: number
  duration_ms: number
  source_in_ms: number
  effect: string
  volume: number
  speed: number
  fade_in_ms: number
  fade_out_ms: number
  loop: boolean
  enabled: boolean
  text: string
  pan?: number
  perspective?: string
  j_cut_ms?: number
  l_cut_ms?: number
  active_speaker?: string
  focus_subject?: string
  x: number
  y: number
  scale: number
}
export interface Shot {
  word_offset?: number | null
  beat_id?: string
  line_id?: string
  offset_ms?: number | null
  timing?: string
  method?: string
  id: string
  segment_id: string
  description: string
  prompt: string
  narrative_purpose?: string
  visible_characters?: string[]
  active_speaker?: string
  apparent_speaker?: string
  focus_subject?: string
  framing?: string
  camera_angle?: string
  speaker_focus_x?: number | null
  speaker_focus_y?: number | null
  anticipation_ms?: number
  reaction_hold_ms?: number
  mouth_animation_enabled?: boolean
  mouth_anchor?: Record<string, number> | null
  eye_anchor?: Record<string, number> | null
  listener_eye_anchor?: Record<string, number> | null
  character_id?: string
  animation_profile_version?: string
  resting_mouth_state?: 'closed' | 'source_open_needs_plate'
  emotion_valence?: number
  focus_lighting_strength?: number
  effect: string
  duration_ms: number
  asset_id: string
}
export interface Chapter {
  manuscript: string
  outline: string
  segments: Segment[]
  audio_plan: string
  style: string
  storyboard: Shot[]
  timeline: {
    clips: Clip[]
    muted: string[]
    duck: boolean
    normalize: boolean
    ending_hold_ms?: number
  }
}
export interface Asset {
  id: string
  title: string
  path: string
  chapter_id: string
  line_id: string
  segment_id: string
  category: string
  source: string
  kind: 'audio' | 'image' | 'video'
  duration_ms: number
  license: string
  parameters?: Record<string, unknown>
}
export function isActiveTake(a: Asset): boolean {
  const st = String(a.parameters?.lifecycle_status || '').toLowerCase()
  return !['candidate', 'rejected', 'superseded', 'failed', 'generating'].includes(st)
}
export type ContentType =
  | 'story'
  | 'series'
  | 'explainer'
  | 'documentary'
  | 'short_social'
  | 'visual_only'
export type InputMode = 'idea' | 'script' | 'educational_brief' | 'visual_only'
export type AspectRatio = '16:9' | '9:16' | '1:1' | 'custom'
export type NarrationMode = 'narrator' | 'dialogue' | 'mixed' | 'none'
export type AnimationMode = 'off' | 'camera' | 'character'
export type VisualStylePreset =
  | 'auto'
  | 'illustrated_2d'
  | 'cinematic_realistic'
  | 'anime'
  | 'editorial_infographic'
  | 'minimal_motion'

export interface ProductionProfile {
  content_type: ContentType
  input_mode: InputMode
  aspect_ratio: AspectRatio
  width: number
  height: number
  narration_mode: NarrationMode
  uses_speech: boolean
  has_lines: boolean
  animation_mode: AnimationMode
  uses_character_animation: boolean
  visual_style_preset: VisualStylePreset
  style_id: string
  target_duration_sec: number
}

export interface Meta {
  genre: string
  additional_genres: string[]
  idea: string
  perspective: string
  style: string
  audience: string
  target_minutes: number
  target_duration_sec?: number
  estimated_chapters: number
  tone: string
  ending: string
  restrictions: string
  instructions: string
  content_type?: ContentType
  input_mode?: InputMode
  aspect_ratio?: AspectRatio
  narration_mode?: NarrationMode
  animation_mode?: AnimationMode
  visual_style_preset?: VisualStylePreset
  image_provider?: string
  pacing?: string
  speech_provider?: string
  visual_quality?: string
  visual_style: string
  style_id?: string
  animation_profile?: AnimationProfile
  level: string
}
export interface FlowRequest {
  id: string
  target: string[]
  title: string
  prompt: string
  references: string[]
  estimate: number
  actual: number | null
  status: 'pending' | 'accepted' | 'rejected'
  attempt: number
}
export interface Content {
  production: {
    manual_balance: number | null
    balance_baseline: number
    limits: Record<string, number>
    requests: FlowRequest[]
  }
  metadata: Meta
  characters: Profile[]
  backgrounds: Profile[]
  bible: { entries: Record<string, string> }
  state: { entries: Record<string, string> }
  voices: Record<
    string,
    { name: string; style: string; speed: number; vieneu_voice?: string }
  >
  assets: Asset[]
  chapters: Record<string, Chapter>
  render: { width: number; height: number; fps: number; crf: number }
}
export interface Session {
  thread_id: string
  module: string
  model: string
  provider: Agent
  status: string
  last_activity: string
  usage: object
}
export interface GitStatus {
  initialized: boolean
  branch: string
  commit: string
  short_commit: string
  head_message: string
  head_time: string
  clean: boolean
  staged: { status: string; path: string }[]
  unstaged: { status: string; path: string }[]
  untracked: string[]
  conflicted: string[]
  pending_count: number
  remotes: string[]
  lfs_detected?: boolean
  repo_size_bytes: number
}
export interface GitCommit {
  commit: string
  short_commit: string
  parents: string[]
  author: string
  time: string
  subject: string
  body: string
  tags: string[]
  files_count: number
  files: { status: string; path: string }[]
}
export interface GitBranch {
  name: string
  commit: string
  time: string
  subject: string
  current: boolean
}
export interface GitTag {
  name: string
  commit: string
  time: string
  message: string
}
export interface GitDiff {
  from_rev: string
  to_rev: string
  files_count: number
  files: { status: string; path: string }[]
  stat: string
  patch_preview: string
}
export interface DeliverableInfo {
  path: string
  exists: boolean
  size_bytes: number
  sha256: string
  duration_ms?: number
  modified_after_export?: boolean
}
export interface FreshnessReason {
  dependency: string
  previous: string
  current: string
  affected?: string
  reason: string
  recommended_action: string
  transitive_via?: string
}
export interface AssetFreshnessState {
  asset_id: string
  title: string
  path: string
  category: string
  kind: string
  freshness: 'CURRENT' | 'STALE' | 'UNKNOWN'
  integrity: 'VALID' | 'MISSING' | 'MODIFIED' | 'INVALID'
  approval: 'GENERATING' | 'CANDIDATE' | 'APPROVED' | 'REJECTED' | 'SUPERSEDED' | 'FAILED'
  reasons: FreshnessReason[]
}
export interface QaApprovalState {
  gate_id: string
  chapter_id: string
  scope: string
  recorded_status: string
  effective_status: 'APPROVED' | 'REOPENED' | 'HISTORICAL'
  reviewed_at: string
  notes: string
  invalidation_reasons: FreshnessReason[]
}
export interface RegenerationPlan {
  chapter_id: string
  changed_inputs: string[]
  stale_assets: AssetFreshnessState[]
  reusable_assets_count: number
  bundle_freshness: {
    freshness: 'CURRENT' | 'STALE' | 'UNKNOWN'
    reasons: FreshnessReason[]
    changed_dependencies: string[]
  }
  qa_approvals: QaApprovalState[]
  reopened_qa_count: number
  steps: {
    order: number
    stage: string
    action: string
    targets: string[]
    consumes_quota: boolean
  }[]
}
export interface OutputBundleStatus {
  exists: boolean
  valid: boolean
  integrity?: 'VALID' | 'MISSING' | 'MODIFIED' | 'INVALID'
  freshness?: 'CURRENT' | 'STALE' | 'UNKNOWN'
  freshness_reasons?: FreshnessReason[]
  externally_modified_files?: string[]
  qa_approvals?: QaApprovalState[]
  stem: string
  timestamp_label: string
  timestamp_iso?: string
  input_git_commit?: string
  input_git_branch?: string
  duration_diff_ms?: number
  duration_consistent?: boolean
  deliverables: Record<'wav' | 'srt' | 'mp4' | 'kdenlive', DeliverableInfo>
  kdenlive_validation?: {
    valid: boolean
    verification_mode: string
    gui_verified: boolean
    track_count?: number
    editable_clip_count?: number
    subtitle_cue_count?: number
    missing_media?: string[]
    errors?: string[]
  }
  errors?: string[]
}
export interface GitOverview {
  status: GitStatus
  branches: { current: string; branches: GitBranch[] }
  tags: GitTag[]
  history: GitCommit[]
  output_bundle: OutputBundleStatus
  active_jobs: boolean
}
export interface RecentSummary {
  has_export: boolean
  draft_changed: boolean
  export_duration_sec?: number
  export_label?: string
  scene_count?: number
  cover_url?: string
  as_of?: string
}
export interface GuideAction {
  id: string
  label: string
  kind: string
  disabled: boolean
  reason: string
}
export interface GuideLastExport {
  draft_placeholders: boolean
  exists: boolean
  integrity: string
  freshness: string
  qa_approved: boolean
  playable: boolean
  mp4_url: string
  wav_url: string
  srt_url: string
  kdenlive_path: string
  duration_sec: number
  created_at: string
  label: string
  chapter_ids: string[]
  file_name: string
}
export interface GuideAffected {
  missing_voices: number
  stale_voices: number
  missing_visuals: number
  stale_visuals: number
  pending_candidates: number
  stale_compositions: number
  affected_scene_ids: string[]
  affected_scene_titles: string[]
}
export interface GuideScene {
  segment_id: string
  index: number
  title: string
  excerpt: string
  thumb_url: string
  line_count: number
  voiced_count: number
  shot_count: number
  visual_count: number
  duration_sec: number
  status: string
  status_label: string
  has_pending_candidates: boolean
  has_changes: boolean
  active_voice_line_ids: string[]
}
export type RecoveryAction = 'configure_voice' | 'configure_provider' | 'review_quota' |
  'choose_file' | 'review_export' | 'view_versions' | 'view_run' | 'resume_run' |
  'review_changes' | 'open_settings' | 'open_agents'

export interface GuideBlocker {
  code: string
  title: string
  message: string
  recovery_label: string
  recovery_action: RecoveryAction
}
export interface GuidedRun {
  paused_reason?: string
  review_segment_id?: string
  review_line_id?: string
  id: string
  chapter_id: string
  kind: 'quick_create' | 'update_changed'
  status: string
  stage: string
  stage_label: string
  completed_steps: number
  total_steps: number
  progress_pct: number
  completed_targets: string[]
  remaining_targets: string[]
  saved_summary: string
  error?: {
    error?: string
    error_code?: string
    user_title?: string
    user_message?: string
    recovery_label?: string
    recovery_action?: RecoveryAction
  } | null
  created_at: string
  updated_at: string
  output_bundle?: Record<string, unknown> | null
}
export interface Guide {
  draft_placeholders: boolean
  undoable_task_id: string
  update_preview: Pick<GuideAffected, 'missing_voices' | 'stale_voices' | 'missing_visuals' | 'stale_visuals'> & {
    summary: string
    first_blocked_scene_id: string
    first_blocked_scene_title: string
    first_blocked_shot_id: string
    needs_visual_attention: boolean
  }
  chapter_id: string
  chapter_title: string
  revision: string
  scope: string
  state:
    | 'empty_idea'
    | 'idea_needs_script'
    | 'proposal_pending'
    | 'needs_assets'
    | 'needs_review'
    | 'draft_changed'
    | 'ready_to_review_export'
    | 'ready'
    | 'running'
    | 'blocked'
    | 'damaged'
  status_label: string
  detail_label: string
  primary_action: GuideAction
  cost_notice: string
  production_profile?: ProductionProfile
  last_export: GuideLastExport
  affected: GuideAffected
  scenes: GuideScene[]
  blocking_reasons: GuideBlocker[]
  active_run: GuidedRun | null
}
export interface ProposalChangeItem {
  id: string
  domain: string
  domain_label: string
  action: string
  title: string
  scene_title: string
  speaker: string
  before: string
  after: string
  affected_lines: number
}
export interface ProposalChanges {
  task_id: string
  revision: string
  summary: string
  impact_summary: string
  changes: ProposalChangeItem[]
}
export interface FriendlyVersion {
  id: string
  label: string
  detail: string
  time: string
  created_at: string
  files: string[]
  is_current: boolean
  has_export: boolean
}
export interface Workspace {
  project: Project
  content: Content
  revision: string
  path: string
  state: { chapter_id?: string; module?: Studio; segment_id?: string }
  sessions: Record<string, Session>
  outdated: string[]
  missing: string[]
  git?: GitStatus
  output_bundle?: OutputBundleStatus
  freshness?: RegenerationPlan
  guide?: Guide
  undo_available?: boolean
}
export interface Settings {
  vieneu_device: string
  whisper_device: string
  whisper_precision: string
  gpu_fallback: boolean
  autosave: boolean
  provider: Agent
  model: string
}
export interface Connection {
  ready: boolean
  quota?: { group: string; window: string; remaining: number }[]
  installed: boolean
  message: string
  checked: string
  account: string
}
export interface Home {
  recent: {
    path: string
    title: string
    id: string
    kind: string
    opened: string
    recent_summary?: RecentSummary
  }[]
  agents: Record<Agent, Connection>
  settings: Settings
  media_policy: {
    google: string
    whisper: boolean
    whisper_compute?: { precision: string; precisions: string[]; automatic: boolean }
    vieneu_compute?: { precision: string; precisions: string[]; automatic: boolean }
    whisper_error?: string
    vieneu: boolean
    vieneu_version: string
    vieneu_voices: Record<string, string>
    piper: boolean
    piper_voices: string[]
    free_tts: boolean
    voice_direction?: Record<
      string,
      {
        label: string
        supported: string[]
        supported_cues: string[]
        conditional: string[]
        unsupported: Record<string, string>
      }
    >
  }
  open: Workspace | null
  ffmpeg: boolean
  ffprobe: boolean
  git?: boolean
  kdenlive?: {
    kdenlive_installed: boolean
    kdenlive_version: string
    melt_installed: boolean
    melt_version: string
  }
}
export interface Task {
  review?: 'accepted' | 'rejected'
  id: string
  kind: string
  status: string
  progress: number
  message: string
  events: string[]
  stream?: string
  created: string
  params: Record<string, unknown>
  result?: {
    proposal?: Record<string, unknown>
    chapter_id?: string
    revision?: string
    path?: string
    asset_id?: string
    takes?: { take: number; asset_id: string; duration_ms: number }[]
    voice_direction?: {
      applied_controls: string[]
      unsupported_controls: { control: string; reason: string }[]
      warnings: string[]
    }
  }
}
export const names = {
  story: 'Sáng tác truyện',
  audio: 'Tạo âm thanh',
  visual: 'Tạo video',
}
export const providers = {
  codex: 'Codex CLI',
  agy: 'Antigravity CLI',
  mock: 'Mô phỏng kiểm thử',
}
export const genres = [
  'Giáo dục',
  'Khoa học',
  'Tài liệu',
  'Công nghệ',
  'Đời sống',
  'Lịch sử',
  'Nghệ thuật',
  'Giới thiệu sản phẩm',
  'Lãng mạn',
  'Học đường',
  'Kinh dị',
  'Bí ẩn',
  'Trinh thám',
  'Kỳ ảo',
  'Khoa học viễn tưởng',
  'Sinh tồn',
  'Kết hợp',
]
export const categories: Record<string, string> = {
  narration: 'Lời kể',
  dialogue: 'Lời thoại',
  ambience: 'Âm thanh môi trường',
  'sound-effects': 'Hiệu ứng âm thanh',
  music: 'Nhạc nền',
  characters: 'Hình nhân vật',
  expressions: 'Biểu cảm',
  backgrounds: 'Bối cảnh',
  illustrations: 'Tranh minh họa',
  props: 'Đạo cụ',
  overlays: 'Lớp phủ',
  effects: 'Hiệu ứng',
  thumbnails: 'Ảnh bìa',
  compositions: 'Cảnh hoạt ảnh',
  mixes: 'Bản phối',
  exports: 'Bản kết xuất',
}
export const tracks: Record<string, string> = {
  V4: 'Phụ đề',
  V3: 'Hiệu ứng',
  V2: 'Lớp phủ',
  V1: 'Hình ảnh',
  A1: 'Lời kể',
  A2: 'Lời thoại',
  A3: 'Môi trường',
  A4: 'Hiệu ứng âm',
  A5: 'Nhạc nền',
}
export const effects: Record<string, string> = {
  none: 'Tĩnh',
  'zoom-in': 'Phóng gần',
  'zoom-out': 'Thu xa',
  'pan-left': 'Lia trái',
  'pan-right': 'Lia phải',
  'pan-up': 'Lia lên',
  'pan-down': 'Lia xuống',
  shake: 'Rung máy',
  fade: 'Mờ dần',
  blur: 'Làm nhòe',
  vignette: 'Tối góc',
  bright: 'Tăng sáng',
  warm: 'Sắc ấm',
  flashback: 'Hồi tưởng',
  dream: 'Giấc mơ',
  horror: 'Kinh dị',
}
export const uid = () => crypto.randomUUID().replaceAll('-', '')
export const stamp = (s: string) =>
  s ? new Date(s).toLocaleString('vi-VN') : 'Chưa kiểm tra'
export const duration = (ms: number) =>
  (ms / 1000).toLocaleString('vi-VN', { maximumFractionDigits: 1 }) + ' giây'
export const formatClock = (sec: number) => {
  if (!sec || sec < 0) return '0:00'
  const total = Math.round(sec)
  const mins = Math.floor(total / 60)
  const rem = total % 60
  return `${mins}:${String(rem).padStart(2, '0')}`
}
const SPEAKER_FALLBACKS: Record<string, string> = {
  narrator: 'Người kể',
  mother: 'Mẹ',
  father: 'Cha',
}
export const displaySpeaker = (raw: string, w?: Workspace | null): string => {
  const key = (raw || '').trim()
  if (!key) return 'Người kể'
  const low = key.toLowerCase()
  const matched = w?.content.characters.find(
    (ch) =>
      ch.id.toLowerCase() === low ||
      ch.name.toLowerCase() === low ||
      ch.aliases.some((al) => al.toLowerCase() === low),
  )
  if (matched) return matched.name
  return SPEAKER_FALLBACKS[low] || key
}
export const friendlyError = (err: unknown): { title: string; message: string; recovery?: string } => {
  const details = (err as { details?: Record<string, unknown> })?.details
  if (details && typeof details.user_message === 'string') {
    return {
      title: String(details.user_title || 'Thao tác chưa hoàn tất'),
      message: details.user_message,
      recovery: typeof details.recovery_label === 'string' ? details.recovery_label : undefined,
    }
  }
  return {
    title: 'Thao tác chưa hoàn tất',
    message: err instanceof Error ? err.message : 'Vui lòng thử lại.',
  }
}
export const mediaUrl = (w: Workspace, a: string) =>
  '/api/work/media/' + w.project.id + '/' + a
let activePath = ''
export function setPath(s: string) {
  activePath = s
}
export async function api<T = any>(route: string, data?: unknown): Promise<T> {
  const r = await fetch('/api/' + route, {
    method: data === undefined ? 'GET' : 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-Studio': '1',
      'X-Studio-Window': sessionStorage.getItem('studioWindow') || '',
      'X-Workspace': encodeURIComponent(activePath),
    },
    body: data === undefined ? undefined : JSON.stringify(data),
  })
  let value
  try {
    value = await r.json()
  } catch {
    throw new Error(
      'Không thể kết nối máy chủ cục bộ. Hãy dùng trình khởi chạy.',
    )
  }
  if (!r.ok)
    throw Object.assign(
      new Error(value.error || 'Không thể thực hiện thao tác.'),
      { details: value },
    )
  return value
}
