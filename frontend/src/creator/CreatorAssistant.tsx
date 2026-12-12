import { usePanelFocus } from './usePanelFocus'
import { useEffect, useRef, useState } from 'react'
import {
  Check,
  RotateCcw,
  Send,
  Settings2,
  Sparkles,
  X,
} from 'lucide-react'
import {
  api,
  friendlyError,
  stamp,
  type Home,
  type ProposalChanges,
  type Task,
  type Workspace,
} from '../types'

interface Props {
  home: Home
  workspace: Workspace
  chapterId: string
  segmentId: string
  undoableTaskId: string
  sceneTitle: string
  tasks: Task[]
  onStartTask: (body: Record<string, unknown>) => Promise<unknown>
  onWorkspaceUpdated: (w: Workspace) => void
  onSaveBeforeApply: () => Promise<Workspace | null>
  onOpenAgentSettings: () => void
  onNotice: (msg: string, bad?: boolean) => void
  onClose: () => void
}

const QUICK_PROMPTS = [
  'Làm lời thoại trong cảnh này tự nhiên và giàu cảm xúc hơn',
  'Rút gọn lời kể cho nhịp phim nhanh và cuốn hút hơn',
  'Viết thêm một câu phản ứng ngắn để cảnh có cao trào rõ hơn',
]

export function CreatorAssistant({
  home,
  workspace,
  chapterId,
  segmentId,
  sceneTitle, undoableTaskId,
  tasks,
  onStartTask,
  onWorkspaceUpdated,
  onSaveBeforeApply,
  onOpenAgentSettings,
  onNotice,
  onClose,
}: Props) {
  const [prompt, setPrompt] = useState('')
  const [sending, setSending] = useState(false)
  const [reviewTask, setReviewTask] = useState<Task | null>(null)
  const [diff, setDiff] = useState<ProposalChanges | null>(null)
  const [diffLoading, setDiffLoading] = useState(false)
  const [applying, setApplying] = useState(false)
  const [undoTaskId, setUndoTaskId] = useState(undoableTaskId)
  const panel = usePanelFocus(onClose)
  useEffect(() => setUndoTaskId(undoableTaskId), [undoableTaskId])
  const [err, setErr] = useState('')

  const cfg = home.settings
  const con = home.agents[cfg.provider]
  const busy = tasks.some((t) => ['pending', 'running'].includes(t.status))

  const recent = tasks
    .filter(
      (t) =>
        t.kind === 'agent' &&
        t.params.chapter_id === chapterId,
    )
    .slice(0, 6)

  const request = useRef(0)
  const currentDiff = diff && reviewTask && diff.task_id === reviewTask.id &&
    diff.revision === workspace.revision ? diff : null

  useEffect(() => {
    const id = ++request.current
    setDiff(null)
    setErr('')
    if (!reviewTask) return
    setDiffLoading(true)
    api<ProposalChanges>('work/task/' + reviewTask.id + '/changes')
      .then((res) => {
        if (id !== request.current) return
        if (res.task_id !== reviewTask.id || res.revision !== workspace.revision)
          throw Error('Đề xuất đã đổi. Hãy xem lại thay đổi mới nhất.')
        setDiff(res)
      })
      .catch((e) => { if (id === request.current) setErr(friendlyError(e).message) })
      .finally(() => { if (id === request.current) setDiffLoading(false) })
    return () => { request.current++ }
  }, [reviewTask?.id, workspace.revision])

  const latestPending = recent.find((t) => !t.review && t.status === 'completed' &&
    t.result?.proposal && Object.keys(t.result.proposal).some((k) => k !== 'reply'))
  useEffect(() => {
    if (latestPending) setReviewTask(latestPending)
  }, [latestPending?.id])

  const send = async (text: string) => {
    const trimmed = text.trim()
    if (!trimmed || !con.ready || busy || sending) return
    setSending(true)
    setErr('')
    try {
      await onStartTask({
        kind: 'agent',
        role: 'story',
        provider: cfg.provider,
        model: cfg.model,
        instruction: trimmed,
        segment_id: segmentId,
      })
      setPrompt('')
    } catch (e) {
      setErr(friendlyError(e).message)
    } finally {
      setSending(false)
    }
  }

  const accept = async () => {
    if (!currentDiff || !reviewTask?.result?.proposal) return
    setApplying(true)
    setErr('')
    try {
      const saved = (await onSaveBeforeApply()) || workspace
      if (saved.revision !== currentDiff.revision) throw Error('Bản đang sửa đã đổi. Hãy xem lại đề xuất.')
      const next = await api<Workspace>('work/task/' + reviewTask.id + '/accept', {
        revision: saved.revision,
        proposal: reviewTask.result.proposal,
      })
      onWorkspaceUpdated(next)
      if (next.undo_available) setUndoTaskId(reviewTask.id)
      setReviewTask(null)
      setDiff(null)
      onNotice('Đã áp dụng thay đổi của trợ lý vào kịch bản.')
    } catch (e) {
      setErr(friendlyError(e).message)
    } finally {
      setApplying(false)
    }
  }

  const reject = async () => {
    if (!reviewTask) return
    setApplying(true)
    try {
      await api('work/task/' + reviewTask.id + '/reject', {})
      setReviewTask(null)
      setDiff(null)
      onNotice('Đã bỏ qua đề xuất.')
    } catch (e) {
      setErr(friendlyError(e).message)
    } finally {
      setApplying(false)
    }
  }

  const undo = async () => {
    if (!undoTaskId) return
    setApplying(true)
    setErr('')
    try {
      const next = await api<Workspace>('work/task/' + undoTaskId + '/undo', {})
      onWorkspaceUpdated(next)
      setUndoTaskId('')
      onNotice('Đã hoàn tác thay đổi vừa áp dụng.')
    } catch (e) {
      setErr(friendlyError(e).message)
    } finally {
      setApplying(false)
    }
  }

  return (
    <aside ref={panel} tabIndex={-1} className="cr-drawer" aria-label="Trợ lý sáng tác">
      <div className="cr-drawer-head">
        <div className="cr-drawer-title">
          <Sparkles size={16} aria-hidden="true" />
          <h2>Trợ lý sáng tác</h2>
        </div>
        <div className="cr-drawer-head-actions">
          <button
            type="button"
            className="cr-icon-btn"
            aria-label="Cài đặt kết nối trợ lý"
            onClick={onOpenAgentSettings}
          >
            <Settings2 size={15} />
          </button>
          <button
            type="button"
            className="cr-icon-btn"
            aria-label="Đóng trợ lý"
            onClick={onClose}
          >
            <X size={16} />
          </button>
        </div>
      </div>

      <div className="cr-drawer-body">
        {sceneTitle && (
          <div className="cr-context-chip">
            Đang tập trung vào: <strong>{sceneTitle}</strong>
          </div>
        )}

        {!con.ready && (
          <div className="cr-inline-alert cr-alert-warn">
            <div>
              <strong>Trợ lý AI chưa kết nối</strong>
              <p>
                Bạn vẫn có thể chỉnh sửa trực tiếp lời thoại và dựng phim hoàn toàn trên máy,
                hoặc kết nối trợ lý để nhờ gợi ý kịch bản.
              </p>
            </div>
            <button
              type="button"
              className="cr-btn cr-btn-subtle cr-btn-sm"
              onClick={onOpenAgentSettings}
            >
              Kết nối trợ lý
            </button>
          </div>
        )}

        {err && <div className="cr-inline-alert cr-alert-err">{err}</div>}

        {undoTaskId && (
          <div className="cr-undo-card">
            <span>Đã áp dụng đề xuất vào phim.</span>
            <button
              type="button"
              className="cr-btn cr-btn-subtle cr-btn-sm"
              disabled={applying}
              onClick={undo}
            >
              <RotateCcw size={13} />
              Hoàn tác
            </button>
          </div>
        )}

        {reviewTask && (
          <section className="cr-diff-panel" aria-label="Xem trước thay đổi">
            <div className="cr-diff-panel-head">
              <strong>Thay đổi đề xuất</strong>
              <button
                type="button"
                className="cr-icon-btn"
                aria-label="Ẩn bảng xem trước"
                onClick={() => setReviewTask(null)}
              >
                <X size={14} />
              </button>
            </div>
            {diffLoading ? (
              <p className="cr-muted">Đang tóm tắt thay đổi…</p>
            ) : currentDiff ? (
              <>
                <p className="cr-diff-summary">{currentDiff.summary}</p>
                {currentDiff.impact_summary && (
                  <p className="cr-diff-impact">{currentDiff.impact_summary}</p>
                )}
                <div className="cr-diff-cards">
                  {currentDiff.changes.map((ch) => (
                    <div className="cr-diff-card" key={ch.id}>
                      <div className="cr-diff-card-head">
                        <span>{ch.title}</span>
                        <span className="cr-pill">{ch.domain_label}</span>
                      </div>
                      {ch.before && (
                        <div className="cr-diff-old">
                          <span>Hiện tại</span>
                          <p>{ch.before}</p>
                        </div>
                      )}
                      {ch.after && (
                        <div className="cr-diff-new">
                          <span>Sau khi sửa</span>
                          <p>{ch.after}</p>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </>
            ) : (
              <p className="cr-muted">
                Chưa tải được bản xem trước của đề xuất này.
              </p>
            )}
            <div className="cr-diff-actions">
              <button
                type="button"
                className="cr-btn cr-btn-primary cr-btn-sm"
                disabled={applying || diffLoading || !currentDiff}
                onClick={accept}
              >
                <Check size={14} />
                {applying ? 'Đang áp dụng…' : 'Áp dụng thay đổi'}
              </button>
              <button
                type="button"
                className="cr-btn cr-btn-ghost cr-btn-sm"
                disabled={applying}
                onClick={reject}
              >
                Bỏ qua
              </button>
            </div>
          </section>
        )}

        <div className="cr-quick-chips">
          {QUICK_PROMPTS.map((q) => (
            <button
              key={q}
              type="button"
              className="cr-chip"
              disabled={!con.ready || busy || sending}
              onClick={() => send(q)}
            >
              {q}
            </button>
          ))}
        </div>

        <div className="cr-chat-list">
          {recent
            .slice()
            .reverse()
            .map((t) => {
              const hasProposal =
                !t.review &&
                t.result?.proposal &&
                Object.keys(t.result.proposal).some((k) => k !== 'reply')
              return (
                <article className="cr-chat-item" key={t.id}>
                  <div className="cr-chat-meta">
                    <span>{String(t.params.instruction || 'Yêu cầu')}</span>
                    <time>{stamp(t.created)}</time>
                  </div>
                  <p>{String(t.result?.proposal?.reply || t.message)}</p>
                  {t.review && (
                    <span className="cr-chat-state">
                      {t.review === 'accepted' ? 'Đã áp dụng' : 'Đã bỏ qua'}
                    </span>
                  )}
                  {hasProposal && (
                    <button
                      type="button"
                      className="cr-btn cr-btn-subtle cr-btn-sm"
                      onClick={() => setReviewTask(t)}
                    >
                      Xem thay đổi
                    </button>
                  )}
                </article>
              )
            })}
        </div>
      </div>

      <form
        className="cr-drawer-composer"
        onSubmit={(e) => {
          e.preventDefault()
          void send(prompt)
        }}
      >
        <label htmlFor="cr-assistant-input" className="sr-only">
          Nhắn yêu cầu cho trợ lý
        </label>
        <textarea
          id="cr-assistant-input"
          rows={2}
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          placeholder="Ví dụ: Làm lời người kể trầm ấm và chậm rãi hơn…"
          disabled={!con.ready}
        />
        <button
          type="submit"
          className="cr-btn cr-btn-primary"
          disabled={!con.ready || busy || sending || !prompt.trim()}
        >
          <Send size={15} />
          {busy || sending ? 'Đang xử lý…' : 'Gửi yêu cầu'}
        </button>
      </form>
    </aside>
  )
}
