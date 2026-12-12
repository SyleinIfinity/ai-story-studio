import { useState } from 'react'
import {
  Check,
  ImagePlus,
  LayoutTemplate,
  LoaderCircle,
  Mic,
  Play,
  SlidersHorizontal,
  Sparkles,
  X,
} from 'lucide-react'
import {
  type Task,
  duration,
  friendlyError,
  isActiveTake,
  mediaUrl,
  type Asset,
  type Line,
  type Shot,
  type Workspace,
} from '../types'

import { usePanelFocus } from './usePanelFocus'

export interface LineDraft {
  text: string
  speaker: string
  newSpeaker: boolean
  emotion: string
  pauseMs: number
}

export const lineDraft = (line: Line): LineDraft => ({
  text: line.text,
  speaker: line.speaker,
  newSpeaker: false,
  emotion: line.emotion,
  pauseMs: line.pause_ms,
})

interface Props {
  workspace: Workspace
  chapterId: string
  segmentId: string
  line: Line | null
  shot: Shot | null
  speakers: { id: string; label: string }[]
  voicePresets?: Record<string, string>
  draft?: LineDraft
  onDraft: (draft: LineDraft) => void
  recordingTask?: Task
  recordingTaskId?: string
  shotGenTask?: Task
  shotGenTaskId?: string
  onSaveLine: (patch: {
    line_id: string
    text: string
    speaker: string
    emotion: string
    pause_after_ms: number
  }) => Promise<void>
  onAssignVoice?: (speaker: string, vieneuVoice: string) => Promise<void>
  onRerecordLine: (line: Line) => Promise<void>
  onPromoteTake: (assetId: string, activeAssetId?: string) => Promise<void>
  onReplaceShotImage: (shot: Shot) => Promise<void>
  onGenerateShotVisual?: (shot: Shot, mode: 'ai' | 'editorial_graphic', prompt: string) => Promise<void>
  onOpenExpert: (studio: 'story' | 'audio' | 'visual') => void
  onClose: () => void
}

const EMOTIONS = [
  'Tự nhiên',
  'Trầm lắng',
  'Hồi hộp',
  'Lo lắng',
  'Sợ hãi',
  'Ấm áp',
  'Buồn bã',
  'Dứt khoát',
]

export function SceneInspector({
  workspace,
  chapterId,
  line,
  shot,
  speakers,
  voicePresets,
  draft,
  onDraft,
  recordingTask,
  recordingTaskId,
  shotGenTask,
  shotGenTaskId,
  onSaveLine,
  onAssignVoice,
  onRerecordLine,
  onPromoteTake,
  onReplaceShotImage,
  onGenerateShotVisual,
  onOpenExpert,
  onClose,
}: Props) {
  const [saving, setSaving] = useState(false)
  const [shotPrompt, setShotPrompt] = useState(shot?.prompt || shot?.description || '')
  const [shotBusy, setShotBusy] = useState(false)
  const [err, setErr] = useState('')
  const panel = usePanelFocus(onClose)
  if (!line && !shot) return null

  const fields = draft || (line && lineDraft(line))
  const { text, speaker, newSpeaker, emotion, pauseMs } = fields || ({} as LineDraft)
  const update = (patch: Partial<LineDraft>) => {
    if (fields) onDraft({ ...fields, ...patch })
  }
  const recording = Boolean(
    recordingTaskId && (!recordingTask || ['pending', 'running'].includes(recordingTask.status)),
  )
  const shotGenerating = Boolean(
    shotGenTaskId && (!shotGenTask || ['pending', 'running'].includes(shotGenTask.status)),
  )
  const valid = Boolean(
    text?.trim() &&
      speaker?.trim() &&
      Number.isInteger(pauseMs) &&
      pauseMs >= 0 &&
      pauseMs <= 60000,
  )
  const lineAssets: Asset[] = line
    ? workspace.content.assets.filter(
        (a) =>
          a.kind === 'audio' &&
          a.chapter_id === chapterId &&
          a.line_id === line.id,
      )
    : []
  const activeTake = lineAssets.filter(isActiveTake).at(-1)
  const candidateTakes = lineAssets.filter(
    (a) => String(a.parameters?.lifecycle_status || '').toLowerCase() === 'candidate',
  )

  const shotCandidates: Asset[] = shot
    ? workspace.content.assets.filter(
        (a) =>
          a.kind === 'image' &&
          a.chapter_id === chapterId &&
          String(a.parameters?.shot_id || '') === shot.id &&
          String(a.parameters?.lifecycle_status || '').toLowerCase() === 'candidate' &&
          !a.parameters?.placeholder &&
          a.id !== shot.asset_id,
      )
    : []

  const curSpeakerVoice = speaker ? workspace.content.voices[speaker]?.vieneu_voice || '' : ''
  const presetEntries = Object.entries(voicePresets || {})

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!line || !valid) return
    setSaving(true)
    setErr('')
    try {
      await onSaveLine({
        line_id: line.id,
        text: text.trim(),
        speaker: newSpeaker ? speaker.trim() : speaker,
        emotion,
        pause_after_ms: pauseMs,
      })
    } catch (error) {
      setErr(friendlyError(error).message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <aside
      ref={panel}
      tabIndex={-1}
      className="cr-inspector"
      aria-label={line ? 'Chỉnh câu thoại' : 'Chỉnh khung hình'}
    >
      <div className="cr-drawer-head">
        <div className="cr-drawer-title">
          <h2>{line ? 'Chỉnh lời & giọng đọc' : 'Khung hình cảnh quay'}</h2>
        </div>
        <button
          type="button"
          className="cr-icon-btn"
          aria-label="Đóng bảng chi tiết"
          onClick={onClose}
        >
          <X size={16} />
        </button>
      </div>

      <div className="cr-drawer-body">
        {err && (
          <div role="alert" className="cr-inline-alert cr-alert-err">
            {err}
          </div>
        )}

        {line && (
          <form className="cr-inspector-form" onSubmit={handleSave}>
            <div className="cr-field">
              <label htmlFor="ins-speaker">Người nói</label>
              <select
                id="ins-speaker"
                value={newSpeaker ? '' : speaker}
                onChange={(e) =>
                  update({ speaker: e.target.value, newSpeaker: !e.target.value })
                }
              >
                {speakers.map((sp) => <option key={sp.id} value={sp.id}>{sp.label}</option>)}
                <option value="">+ Thêm người nói mới...</option>
              </select>
              {newSpeaker && (
                <>
                  <label htmlFor="ins-new-speaker">Tên người nói mới</label>
                  <input
                    id="ins-new-speaker"
                    required
                    value={speaker}
                    onChange={(e) => update({ speaker: e.target.value })}
                  />
                </>
              )}
            </div>

            {onAssignVoice && presetEntries.length > 0 && !newSpeaker && speaker && (
              <div className="cr-field">
                <label htmlFor="ins-voice-preset">Giọng đọc của người nói này</label>
                <select
                  id="ins-voice-preset"
                  value={curSpeakerVoice}
                  onChange={async (e) => {
                    try {
                      await onAssignVoice(speaker, e.target.value)
                    } catch (error) {
                      setErr(friendlyError(error).message)
                    }
                  }}
                >
                  <option value="">Tự chọn giọng phù hợp</option>
                  {presetEntries.map(([name, desc]) => (
                    <option key={name} value={name}>
                      {desc && desc.includes(name) ? desc : desc ? `${name} — ${desc}` : name}
                    </option>
                  ))}
                </select>
              </div>
            )}

            <div className="cr-field">
              <label htmlFor="ins-text">Lời đọc</label>
              <textarea
                id="ins-text"
                rows={4}
                value={text}
                onChange={(e) => update({ text: e.target.value })}
              />
            </div>

            <div className="cr-pair-row">
              <div className="cr-field">
                <label htmlFor="ins-emotion">Sắc thái giọng</label>
                <select
                  id="ins-emotion"
                  value={EMOTIONS.includes(emotion) ? emotion : ''}
                  onChange={(e) => update({ emotion: e.target.value })}
                >
                  {!EMOTIONS.includes(emotion) && emotion && (
                    <option value="">{emotion}</option>
                  )}
                  {EMOTIONS.map((em) => (
                    <option key={em} value={em}>
                      {em}
                    </option>
                  ))}
                </select>
              </div>
              <div className="cr-field">
                <label htmlFor="ins-pause">Khoảng nghỉ sau câu (ms)</label>
                <input
                  id="ins-pause"
                  type="number"
                  required
                  min={0}
                  max={60000}
                  step={1}
                  value={Number.isFinite(pauseMs) ? pauseMs : ''}
                  onChange={(e) => update({ pauseMs: e.target.valueAsNumber })}
                />
              </div>
            </div>

            <div className="cr-inspector-actions">
              <button
                type="submit"
                className="cr-btn cr-btn-primary"
                disabled={saving || recording || !valid}
              >
                <Check size={15} />
                {saving ? 'Đang lưu…' : 'Lưu câu này'}
              </button>
              <button
                type="button"
                className="cr-btn cr-btn-subtle"
                disabled={saving || recording || !valid}
                onClick={async () => {
                  setSaving(true)
                  setErr('')
                  try {
                    await onRerecordLine({
                      ...line,
                      text: text.trim(),
                      speaker: newSpeaker ? speaker.trim() : speaker,
                      emotion,
                      pause_ms: pauseMs,
                    })
                  } catch (e) {
                    setErr(friendlyError(e).message)
                  } finally {
                    setSaving(false)
                  }
                }}
              >
                <Mic size={15} />
                Thu lại câu này
              </button>
            </div>

            {recordingTaskId && (
              <p role="status">
                {recordingTask?.message || 'Đang chuẩn bị thu giọng…'}
              </p>
            )}
            <div className="cr-take-section">
              <h3>Bản thu giọng hiện tại</h3>
              {activeTake ? (
                <div className="cr-take-box">
                  <div className="cr-take-meta">
                    <span className="cr-pill cr-pill-ok">Đang dùng trong phim</span>
                    <span>{duration(activeTake.duration_ms)}</span>
                  </div>
                  <audio controls src={mediaUrl(workspace, activeTake.id)} />
                </div>
              ) : (
                <p className="cr-muted">
                  Câu này chưa có bản thu giọng. Nhấn “Thu lại câu này” hoặc “Cập nhật phần đã sửa”.
                </p>
              )}

              {candidateTakes.length > 0 && (
                <div className="cr-candidates">
                  <h3>Bản thu mới chờ bạn chọn</h3>
                  {candidateTakes.map((cand) => (
                    <div className="cr-take-box" key={cand.id}>
                      <div className="cr-take-meta">
                        <span>Bản thử · {duration(cand.duration_ms)}</span>
                        <button
                          type="button"
                          className="cr-btn cr-btn-subtle cr-btn-sm"
                          onClick={() => void onPromoteTake(cand.id, activeTake?.id)}
                        >
                          <Play size={12} />
                          Dùng bản này
                        </button>
                      </div>
                      <audio controls src={mediaUrl(workspace, cand.id)} />
                    </div>
                  ))}
                </div>
              )}
            </div>

            <button
              type="button"
              className="cr-btn cr-btn-ghost cr-btn-sm cr-expert-link"
              onClick={() => onOpenExpert('audio')}
            >
              <SlidersHorizontal size={14} />
              Mở tinh chỉnh âm thanh nâng cao
            </button>
          </form>
        )}

        {shot && !line && (
          <div className="cr-shot-inspector">
            {shot.asset_id && (
              <img
                className="cr-shot-large"
                src={mediaUrl(workspace, shot.asset_id)}
                alt={shot.description || 'Khung hình cảnh'}
              />
            )}

            <div className="cr-field">
              <label htmlFor="ins-shot-prompt">Mô tả nội dung khung hình</label>
              <textarea
                id="ins-shot-prompt"
                rows={3}
                value={shotPrompt}
                onChange={(e) => setShotPrompt(e.target.value)}
                placeholder="Mô tả rõ bối cảnh, ánh sáng, bố cục bạn muốn cho khung hình này…"
              />
            </div>

            <div className="cr-inspector-actions cr-inspector-stack">
              {onGenerateShotVisual && (
                <>
                  <button
                    type="button"
                    className="cr-btn cr-btn-primary"
                    disabled={shotBusy || shotGenerating}
                    onClick={async () => {
                      setShotBusy(true)
                      setErr('')
                      try {
                        await onGenerateShotVisual(shot, 'ai', shotPrompt.trim())
                      } catch (e) {
                        setErr(friendlyError(e).message)
                      } finally {
                        setShotBusy(false)
                      }
                    }}
                  >
                    {shotGenerating ? (
                      <LoaderCircle size={15} className="spin" />
                    ) : (
                      <Sparkles size={15} />
                    )}
                    {shotGenerating ? 'Đang tạo ảnh AI…' : 'Tạo ảnh bằng AI'}
                  </button>
                  <button
                    type="button"
                    className="cr-btn cr-btn-subtle"
                    disabled={shotBusy || shotGenerating}
                    onClick={async () => {
                      setShotBusy(true)
                      setErr('')
                      try {
                        await onGenerateShotVisual(
                          shot,
                          'editorial_graphic',
                          shotPrompt.trim(),
                        )
                      } catch (e) {
                        setErr(friendlyError(e).message)
                      } finally {
                        setShotBusy(false)
                      }
                    }}
                  >
                    <LayoutTemplate size={15} />
                    Tạo đồ họa nội dung (tức thì)
                  </button>
                </>
              )}
              <button
                type="button"
                className="cr-btn cr-btn-subtle"
                disabled={shotBusy || shotGenerating}
                onClick={() => void onReplaceShotImage(shot)}
              >
                <ImagePlus size={15} />
                Đổi ảnh từ máy tính
              </button>
              <button
                type="button"
                className="cr-btn cr-btn-ghost cr-btn-sm"
                onClick={() => onOpenExpert('visual')}
              >
                <SlidersHorizontal size={14} />
                Chỉnh sâu trong Công cụ nâng cao
              </button>
            </div>

            {shotGenTaskId && (
              <p role="status" className="cr-muted">
                {shotGenTask?.message || 'Đang tạo hình ảnh mới…'}
              </p>
            )}

            {shotCandidates.length > 0 && (
              <div className="cr-candidates">
                <h3>Hình mới chờ bạn chọn</h3>
                {shotCandidates.map((cand) => (
                  <div className="cr-take-box" key={cand.id}>
                    <img
                      className="cr-shot-large"
                      src={mediaUrl(workspace, cand.id)}
                      alt={cand.title || 'Hình ứng viên'}
                    />
                    <div className="cr-take-meta">
                      <span>{cand.title || 'Bản tạo mới'}</span>
                      <button
                        type="button"
                        className="cr-btn cr-btn-subtle cr-btn-sm"
                        onClick={() => void onPromoteTake(cand.id, shot.asset_id || undefined)}
                      >
                        <Check size={12} />
                        Dùng ảnh này
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </aside>
  )
}
