import { useEffect, useState } from 'react'
import { Check, LoaderCircle, Volume2 } from 'lucide-react'
import {
  api,
  displaySpeaker,
  friendlyError,
  mediaUrl,
  type Guide,
  type Home,
  type Task,
  type Workspace,
} from '../types'
import { Modal } from '../ui'

interface Props {
  home: Home
  workspace: Workspace
  chapterId: string
  speakers: { id: string; label: string }[]
  tasks: Task[]
  onStartTask: (body: Record<string, unknown>) => Promise<{ id: string }>
  onSaveBeforeApply: () => Promise<Workspace | null>
  onUpdated: (workspace: Workspace, guide: Guide) => void
  onNotice: (msg: string, bad?: boolean) => void
  onClose: () => void
}

export function VoicesModal({
  home,
  workspace,
  chapterId,
  speakers,
  tasks,
  onStartTask,
  onSaveBeforeApply,
  onUpdated,
  onNotice,
  onClose,
}: Props) {
  const [presets, setPresets] = useState<Record<string, string>>(
    home.media_policy?.vieneu_voices || {},
  )
  const [savingSpeaker, setSavingSpeaker] = useState('')
  const [previewTaskBySpeaker, setPreviewTaskBySpeaker] = useState<Record<string, string>>({})
  const [previewAudioBySpeaker, setPreviewAudioBySpeaker] = useState<Record<string, string>>({})

  useEffect(() => {
    api<{ voices: Record<string, string> }>('work/voices/presets')
      .then((res) => {
        if (res.voices && Object.keys(res.voices).length) setPresets(res.voices)
      })
      .catch(() => {})
  }, [])

  useEffect(() => {
    for (const [speaker, tid] of Object.entries(previewTaskBySpeaker)) {
      const task = tasks.find((t) => t.id === tid)
      if (task?.status === 'completed' && task.result?.asset_id && !previewAudioBySpeaker[speaker]) {
        setPreviewAudioBySpeaker((old) => ({ ...old, [speaker]: task.result!.asset_id! }))
      }
    }
  }, [tasks, previewTaskBySpeaker, previewAudioBySpeaker])

  const presetEntries = Object.entries(presets)

  const saveSpeakerVoice = async (speaker: string, vieneuVoice: string, speed: number) => {
    if (savingSpeaker) return
    setSavingSpeaker(speaker)
    try {
      const saved = (await onSaveBeforeApply()) || workspace
      const res = await api<{ workspace: Workspace; guide: Guide }>('work/voices/assign', {
        chapter_id: chapterId,
        speaker,
        vieneu_voice: vieneuVoice,
        speed,
        expected_revision: saved.revision,
      })
      onUpdated(res.workspace, res.guide)
      onNotice(`Đã chọn giọng “${vieneuVoice || 'Mặc định'}” cho ${displaySpeaker(speaker, workspace)}.`)
    } catch (err) {
      onNotice(friendlyError(err).message, true)
    } finally {
      setSavingSpeaker('')
    }
  }

  const auditionSpeaker = async (speaker: string) => {
    try {
      const task = await onStartTask({
        kind: 'voice-preview',
        chapter_id: chapterId,
        provider: 'vieneu',
        profile_id: speaker,
      })
      setPreviewTaskBySpeaker((old) => ({ ...old, [speaker]: task.id }))
      setPreviewAudioBySpeaker((old) => {
        const next = { ...old }
        delete next[speaker]
        return next
      })
    } catch (err) {
      onNotice(friendlyError(err).message, true)
    }
  }

  return (
    <Modal title="Giọng đọc trong phim" close={onClose}>
      <div className="cr-voices-list">
        <p className="cr-muted">
          Chọn giọng tiếng Việt chạy trực tiếp trên máy cho từng người nói. Thay đổi giọng chỉ ảnh hưởng những câu của người nói đó.
        </p>

        {speakers.map((sp) => {
          const current = workspace.content.voices[sp.id]
          const curPreset = current?.vieneu_voice || ''
          const curSpeed = current?.speed || 1
          const tid = previewTaskBySpeaker[sp.id]
          const pTask = tasks.find((t) => t.id === tid)
          const previewing = Boolean(tid && (!pTask || ['pending', 'running'].includes(pTask.status)))
          const previewAssetId = previewAudioBySpeaker[sp.id]

          return (
            <div key={sp.id} className="cr-voice-card">
              <div className="cr-voice-card-head">
                <strong>{sp.label}</strong>
                <button
                  type="button"
                  className="cr-btn cr-btn-subtle cr-btn-sm"
                  disabled={previewing || Boolean(savingSpeaker)}
                  onClick={() => void auditionSpeaker(sp.id)}
                >
                  {previewing ? <LoaderCircle size={13} className="spin" /> : <Volume2 size={13} />}
                  {previewing ? 'Đang tạo mẫu…' : 'Nghe thử giọng'}
                </button>
              </div>

              <div className="cr-pair-row">
                <div className="cr-field">
                  <label htmlFor={`vp-${sp.id}`}>Giọng đọc</label>
                  <select
                    id={`vp-${sp.id}`}
                    value={curPreset}
                    disabled={Boolean(savingSpeaker)}
                    onChange={(e) => void saveSpeakerVoice(sp.id, e.target.value, curSpeed)}
                  >
                    <option value="">Tự chọn giọng phù hợp</option>
                    {presetEntries.map(([name, desc]) => (
                      <option key={name} value={name}>
                        {desc && desc.includes(name) ? desc : desc ? `${name} — ${desc}` : name}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="cr-field">
                  <label htmlFor={`vs-${sp.id}`}>Tốc độ ({curSpeed.toFixed(2)}×)</label>
                  <select
                    id={`vs-${sp.id}`}
                    value={String(curSpeed)}
                    disabled={Boolean(savingSpeaker)}
                    onChange={(e) =>
                      void saveSpeakerVoice(sp.id, curPreset, Number(e.target.value) || 1)
                    }
                  >
                    {!['0.85', '0.95', '1', '1.08', '1.15'].includes(String(curSpeed)) && (
                      <option value={String(curSpeed)}>Tùy chỉnh ({curSpeed.toFixed(2)}×)</option>
                    )}
                    <option value="0.85">Chậm rãi (0.85×)</option>
                    <option value="0.95">Hơi chậm (0.95×)</option>
                    <option value="1">Tự nhiên (1.00×)</option>
                    <option value="1.08">Nhanh nhẹ (1.08×)</option>
                    <option value="1.15">Nhanh rõ (1.15×)</option>
                  </select>
                </div>
              </div>

              {previewAssetId && (
                <audio
                  className="cr-voice-preview-audio"
                  controls
                  autoPlay
                  src={mediaUrl(workspace, previewAssetId)}
                />
              )}
            </div>
          )
        })}

        <div className="cr-modal-actions">
          <button type="button" className="cr-btn cr-btn-primary" onClick={onClose}>
            <Check size={15} />
            Xong
          </button>
        </div>
      </div>
    </Modal>
  )
}
