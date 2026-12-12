import { useState } from 'react'
import { Check } from 'lucide-react'
import {
  api,
  friendlyError,
  type AnimationMode,
  type AspectRatio,
  type ContentType,
  type Guide,
  type NarrationMode,
  type VisualStylePreset,
  type Workspace,
} from '../types'
import { Modal } from '../ui'

interface Props {
  workspace: Workspace
  chapterId: string
  initialAspect?: AspectRatio
  onSaveBeforeApply: () => Promise<Workspace | null>
  onUpdated: (workspace: Workspace, guide: Guide) => void
  onNotice: (msg: string, bad?: boolean) => void
  onClose: () => void
}

export function FilmSettingsModal({
  workspace,
  chapterId,
  initialAspect,
  onSaveBeforeApply,
  onUpdated,
  onNotice,
  onClose,
}: Props) {
  const m = workspace.content.metadata
  const [title, setTitle] = useState(workspace.project.title)
  const [contentType, setContentType] = useState<ContentType>(m.content_type || 'story')
  const [aspectRatio, setAspectRatio] = useState<AspectRatio>(
    initialAspect || m.aspect_ratio || '16:9',
  )
  const [narrationMode, setNarrationMode] = useState<NarrationMode>(m.narration_mode || 'narrator')
  const [animationMode, setAnimationMode] = useState<AnimationMode>(m.animation_mode || 'camera')
  const [visualStylePreset, setVisualStylePreset] = useState<VisualStylePreset>(
    m.visual_style_preset || 'auto',
  )
  const [targetDurationSec, setTargetDurationSec] = useState<number>(
    m.target_duration_sec || Math.round((m.target_minutes || 1) * 60),
  )
  const [saving, setSaving] = useState(false)

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!title.trim() || saving) return
    setSaving(true)
    try {
      const saved = (await onSaveBeforeApply()) || workspace
      const res = await api<{ workspace: Workspace; guide: Guide }>('work/project/settings', {
        chapter_id: chapterId,
        expected_revision: saved.revision,
        title: title.trim(),
        content_type: contentType,
        aspect_ratio: aspectRatio,
        narration_mode: narrationMode,
        animation_mode: animationMode,
        visual_style_preset: visualStylePreset,
        target_duration_sec: Math.max(0, Math.round(targetDurationSec || 0)),
      })
      onUpdated(res.workspace, res.guide)
      onNotice('Đã lưu thiết lập định dạng và phong cách phim.')
      onClose()
    } catch (err) {
      onNotice(friendlyError(err).message, true)
    } finally {
      setSaving(false)
    }
  }

  return (
    <Modal title="Thiết lập phim" close={onClose}>
      <form className="cr-modal-form" onSubmit={handleSave}>
        <div className="cr-field">
          <label htmlFor="fs-title">Tên phim</label>
          <input
            id="fs-title"
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            required
          />
        </div>

        <div className="cr-pair-row">
          <div className="cr-field">
            <label htmlFor="fs-content-type">Loại video</label>
            <select
              id="fs-content-type"
              value={contentType}
              onChange={(e) => {
                const next = e.target.value as ContentType
                setContentType(next)
                if (next === 'visual_only') setNarrationMode('none')
                if (next === 'explainer') {
                  setAnimationMode('off')
                  setVisualStylePreset('editorial_infographic')
                }
              }}
            >
              <option value="story">Kể chuyện / Phim ngắn</option>
              <option value="explainer">Giải thích / Giáo dục</option>
              <option value="documentary">Tài liệu / Phân tích</option>
              <option value="short_social">Video ngắn (Shorts / Reels)</option>
              <option value="visual_only">Video hình ảnh không lời</option>
              <option value="series">Phim nhiều tập</option>
            </select>
          </div>

          <div className="cr-field">
            <label htmlFor="fs-aspect">Khung hình</label>
            <select
              id="fs-aspect"
              value={aspectRatio}
              onChange={(e) => setAspectRatio(e.target.value as AspectRatio)}
            >
              <option value="16:9">16:9 Ngang (YouTube · 1920×1080)</option>
              <option value="9:16">9:16 Dọc (Shorts / TikTok · 1080×1920)</option>
              <option value="1:1">1:1 Vuông (Mạng xã hội · 1080×1080)</option>
              {aspectRatio === 'custom' && (
                <option value="custom">
                  Tùy chỉnh ({workspace.content.render.width}×{workspace.content.render.height})
                </option>
              )}
            </select>
          </div>
        </div>

        <div className="cr-pair-row">
          <div className="cr-field">
            <label htmlFor="fs-style">Phong cách hình ảnh</label>
            <select
              id="fs-style"
              value={visualStylePreset}
              onChange={(e) => setVisualStylePreset(e.target.value as VisualStylePreset)}
            >
              <option value="auto">Tự động theo nội dung</option>
              <option value="cinematic_realistic">Điện ảnh chân thực</option>
              <option value="illustrated_2d">Minh họa 2D điện ảnh</option>
              <option value="anime">Anime hiện đại</option>
              <option value="editorial_infographic">Đồ họa giải thích (Infographic)</option>
              <option value="minimal_motion">Tối giản hiện đại</option>
            </select>
          </div>

          <div className="cr-field">
            <label htmlFor="fs-narration">Lời dẫn &amp; thoại</label>
            <select
              id="fs-narration"
              value={narrationMode}
              onChange={(e) => setNarrationMode(e.target.value as NarrationMode)}
            >
              <option value="narrator">Giọng người kể</option>
              <option value="dialogue">Hội thoại nhân vật</option>
              <option value="mixed">Kết hợp kể chuyện &amp; thoại</option>
              <option value="none">Không lời (chỉ hình &amp; nhạc)</option>
            </select>
          </div>
        </div>

        <div className="cr-pair-row">
          <div className="cr-field">
            <label htmlFor="fs-anim">Chuyển động hình ảnh</label>
            <select
              id="fs-anim"
              value={animationMode}
              onChange={(e) => setAnimationMode(e.target.value as AnimationMode)}
            >
              <option value="off">Tĩnh rõ nét (phù hợp bài giảng / đồ họa)</option>
              <option value="camera">Chuyển động máy quay nhẹ (zoom / lia)</option>
              <option value="character">Hoạt ảnh biểu cảm nhân vật</option>
            </select>
          </div>

          <div className="cr-field">
            <label htmlFor="fs-duration">Thời lượng mục tiêu (giây)</label>
            <input
              id="fs-duration"
              type="number"
              min={10}
              max={3600}
              step={5}
              value={targetDurationSec}
              onChange={(e) => setTargetDurationSec(Number(e.target.value) || 0)}
            />
          </div>
        </div>

        <div className="cr-modal-actions">
          <button type="button" className="cr-btn cr-btn-ghost" onClick={onClose}>
            Đóng
          </button>
          <button type="submit" className="cr-btn cr-btn-primary" disabled={saving || !title.trim()}>
            <Check size={15} />
            {saving ? 'Đang lưu…' : 'Lưu thiết lập'}
          </button>
        </div>
      </form>
    </Modal>
  )
}
