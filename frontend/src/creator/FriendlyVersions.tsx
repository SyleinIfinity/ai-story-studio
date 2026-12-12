import { useEffect, useState } from 'react'
import { CheckCircle2, Clock, Film, RotateCcw } from 'lucide-react'
import {
  api,
  friendlyError,
  stamp,
  type FriendlyVersion,
  type Guide,
  type Workspace,
} from '../types'
import { Modal } from '../ui'

interface Props {
  chapterId: string
  revision: string
  onBeforeRestore: () => boolean
  onRestored: (workspace: Workspace, guide: Guide) => void
  onClose: () => void
  onNotice: (msg: string, bad?: boolean) => void
}

export function FriendlyVersions({
  chapterId,
  revision,
  onRestored,
  onBeforeRestore,
  onClose,
  onNotice,
}: Props) {
  const [items, setItems] = useState<FriendlyVersion[]>([])
  const [loading, setLoading] = useState(true)
  const [restoringId, setRestoringId] = useState('')
  const [confirmId, setConfirmId] = useState('')
  const [err, setErr] = useState('')

  useEffect(() => {
    let alive = true
    setLoading(true)
    setErr('')
    api<FriendlyVersion[]>('work/versions')
      .then((rows) => {
        if (alive) setItems(rows)
      })
      .catch((e) => {
        if (alive) setErr(friendlyError(e).message)
      })
      .finally(() => {
        if (alive) setLoading(false)
      })
    return () => {
      alive = false
    }
  }, [])

  const restore = async (id: string) => {
    if (!onBeforeRestore()) return
    setRestoringId(id)
    setErr('')
    try {
      const res = await api<{ workspace: Workspace; guide: Guide }>(
        'work/versions/restore',
        {
          id,
          chapter_id: chapterId,
          expected_revision: revision,
        },
      )
      onRestored(res.workspace, res.guide)
      onNotice(res.guide.chapter_id === chapterId
        ? 'Đã khôi phục bản lưu đã chọn.'
        : `Đã khôi phục bản lưu và mở tập “${res.guide.chapter_title}”.`)
      onClose()
    } catch (e) {
      setErr(friendlyError(e).message)
    } finally {
      setRestoringId('')
      setConfirmId('')
    }
  }

  return (
    <Modal title="Lịch sử bản lưu" close={onClose} wide>
      <p className="cr-modal-note">
        Mọi thay đổi quan trọng đều được lưu tự động trên máy. Khi quay lại một bản cũ,
        bản hiện tại luôn được sao lưu an toàn trước để bạn không mất công việc.
      </p>

      {err && <div className="cr-inline-alert cr-alert-err">{err}</div>}

      {loading ? (
        <p className="cr-muted">Đang tải danh sách bản lưu…</p>
      ) : items.length === 0 ? (
        <p className="cr-muted">Chưa có bản lưu trước đó cho dự án này.</p>
      ) : (
        <div className="cr-version-list">
          {items.slice(0, 25).map((v) => (
            <div
              className={`cr-version-row ${v.is_current ? 'is-current' : ''}`}
              key={v.id}
            >
              <div className="cr-version-info">
                <div className="cr-version-head">
                  <strong>{v.label}</strong>
                  {v.is_current && (
                    <span className="cr-pill cr-pill-ok">
                      <CheckCircle2 size={12} />
                      Đang mở
                    </span>
                  )}
                  {v.has_export && (
                    <span className="cr-pill cr-pill-accent">
                      <Film size={12} />
                      Có bản phim
                    </span>
                  )}
                </div>
                <div className="cr-version-meta">
                  <Clock size={12} aria-hidden="true" />
                  <span>{stamp(v.created_at || v.time)}</span>
                  <span>·</span>
                  <span>{v.detail}</span>
                </div>
              </div>

              <div className="cr-version-act">
                {v.is_current ? null : confirmId === v.id ? (
                  <div className="cr-confirm-inline">
                    <button
                      type="button"
                      className="cr-btn cr-btn-primary cr-btn-sm"
                      disabled={Boolean(restoringId)}
                      onClick={() => restore(v.id)}
                    >
                      {restoringId === v.id ? 'Đang khôi phục…' : 'Xác nhận quay lại'}
                    </button>
                    <button
                      type="button"
                      className="cr-btn cr-btn-ghost cr-btn-sm"
                      disabled={Boolean(restoringId)}
                      onClick={() => setConfirmId('')}
                    >
                      Hủy
                    </button>
                  </div>
                ) : (
                  <button
                    type="button"
                    className="cr-btn cr-btn-subtle cr-btn-sm"
                    disabled={Boolean(restoringId)}
                    onClick={() => setConfirmId(v.id)}
                  >
                    <RotateCcw size={13} />
                    Quay lại bản này
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </Modal>
  )
}
