import { useState } from 'react'
import { Check, FolderOpen, Music, Trash2, Wand2 } from 'lucide-react'
import { api, friendlyError, type Guide, type Workspace } from '../types'
import { Modal } from '../ui'

interface Props {
  workspace: Workspace
  chapterId: string
  onSaveBeforeApply: () => Promise<Workspace | null>
  onUpdated: (workspace: Workspace, guide: Guide) => void
  onNotice: (msg: string, bad?: boolean) => void
  onClose: () => void
}

const MOODS: { id: 'calm' | 'cinematic' | 'mystery' | 'bright'; label: string }[] = [
  { id: 'calm', label: 'Êm dịu · Giải thích' },
  { id: 'cinematic', label: 'Điện ảnh · Kể chuyện' },
  { id: 'mystery', label: 'Huyền bí · Trầm lắng' },
  { id: 'bright', label: 'Tươi sáng · Nhịp nhanh' },
]

export function SoundtrackModal({
  workspace,
  chapterId,
  onSaveBeforeApply,
  onUpdated,
  onNotice,
  onClose,
}: Props) {
  const ch = workspace.content.chapters[chapterId]
  const musicClip = ch?.timeline.clips.find((cl) => cl.track === 'A5')
  const musicAsset = musicClip
    ? workspace.content.assets.find((a) => a.id === musicClip.asset_id)
    : null

  const [mood, setMood] = useState<'calm' | 'cinematic' | 'mystery' | 'bright'>('calm')
  const [volume, setVolume] = useState<number>(musicClip?.volume ?? 0.22)
  const [busy, setBusy] = useState(false)

  const runAction = async (payload: Record<string, unknown>, okMsg: string) => {
    setBusy(true)
    try {
      const saved = (await onSaveBeforeApply()) || workspace
      const res = await api<{ workspace: Workspace; guide: Guide }>('work/audio/soundtrack', {
        chapter_id: chapterId,
        expected_revision: saved.revision,
        ...payload,
      })
      onUpdated(res.workspace, res.guide)
      onNotice(okMsg)
    } catch (err) {
      onNotice(friendlyError(err).message, true)
    } finally {
      setBusy(false)
    }
  }

  const pickFile = async () => {
    try {
      const picked = await api<{ grant?: string }>('pick', { kind: 'media' })
      if (!picked.grant) return
      await runAction(
        { action: 'attach', grant: picked.grant, volume },
        'Đã gắn nhạc nền từ máy tính (tự động giảm nhỏ khi có giọng đọc).',
      )
    } catch (err) {
      onNotice(friendlyError(err).message, true)
    }
  }

  return (
    <Modal title="Nhạc nền & không gian âm thanh" close={onClose}>
      <div className="cr-modal-form">
        <div className="cr-soundtrack-status">
          <Music size={18} aria-hidden="true" />
          <div>
            <strong>{musicAsset ? musicAsset.title : 'Chưa gắn nhạc nền'}</strong>
            <p className="cr-muted">
              {musicClip
                ? `Âm lượng ${Math.round((musicClip.volume || 0.22) * 100)}% · Tự động hạ nhỏ khi có lời đọc.`
                : 'Chọn tệp nhạc từ máy tính hoặc tạo nhanh một lớp nhạc nền êm dịu chạy cục bộ.'}
            </p>
          </div>
          {musicClip && (
            <button
              type="button"
              className="cr-btn cr-btn-ghost cr-btn-sm"
              disabled={busy}
              onClick={() => void runAction({ action: 'remove' }, 'Đã gỡ nhạc nền.')}
            >
              <Trash2 size={14} />
              Gỡ nhạc
            </button>
          )}
        </div>

        <div className="cr-field">
          <label htmlFor="st-vol">Âm lượng nhạc nền ({Math.round(volume * 100)}%)</label>
          <input
            id="st-vol"
            type="range"
            min={0.05}
            max={0.6}
            step={0.01}
            value={volume}
            onChange={(e) => setVolume(Number(e.target.value))}
          />
          {musicClip && Math.abs(volume - musicClip.volume) >= 0.01 && (
            <button
              type="button"
              className="cr-btn cr-btn-subtle cr-btn-sm"
              disabled={busy}
              onClick={() =>
                void runAction({ action: 'volume', volume }, 'Đã cập nhật âm lượng nhạc nền.')
              }
            >
              Áp dụng âm lượng {Math.round(volume * 100)}%
            </button>
          )}
        </div>

        <div className="cr-field">
          <label>Tạo nhanh nhạc nền không gian (miễn phí, chạy cục bộ)</label>
          <div className="cr-mood-grid">
            {MOODS.map((item) => (
              <button
                key={item.id}
                type="button"
                className={`cr-chip ${mood === item.id ? 'is-active' : ''}`}
                onClick={() => setMood(item.id)}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>

        <div className="cr-modal-actions">
          <button
            type="button"
            className="cr-btn cr-btn-subtle"
            disabled={busy}
            onClick={() => void pickFile()}
          >
            <FolderOpen size={15} />
            Chọn tệp nhạc từ máy
          </button>
          <button
            type="button"
            className="cr-btn cr-btn-primary"
            disabled={busy}
            onClick={() =>
              void runAction(
                { action: 'generate_ambient', mood, volume },
                'Đã tạo và gắn nhạc nền không gian cho phim.',
              )
            }
          >
            <Wand2 size={15} />
            {busy ? 'Đang tạo nhạc nền…' : 'Tạo & gắn nhạc nền'}
          </button>
          <button type="button" className="cr-btn cr-btn-ghost" onClick={onClose}>
            <Check size={15} />
            Xong
          </button>
        </div>
      </div>
    </Modal>
  )
}
