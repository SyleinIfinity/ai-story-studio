import { useState } from 'react'
import {
  Bot,
  Send,
  Settings2,
  RotateCcw,
  History,
  ChevronDown,
  Check,
  Square,
  MessageSquareText,
} from 'lucide-react'
import { useDesk } from './context'
import { api, providers, stamp, type ProposalChanges, type Task } from './types'
import { Field, Modal } from './ui'
const actions = {
  story: [
    'Gợi ý tưởng',
    'Lập cốt truyện',
    'Lập dàn ý',
    'Viết truyện và hồ sơ',
    'Viết chương',
    'Viết giai đoạn',
    'Tạo phân đoạn',
    'Tạo lời kể',
    'Viết hội thoại',
    'Viết tiếp',
    'Viết lại đoạn chọn',
    'Mở rộng đoạn chọn',
    'Rút gọn đoạn chọn',
    'Đề xuất hướng khác',
    'Nhận xét bản thảo',
  ],
  audio: [
    'Lập kế hoạch âm thanh',
    'Gợi ý giọng nhân vật',
    'Điều chỉnh nhạc nền',
  ],
  visual: ['Lập bảng phân cảnh', 'Gợi ý bố cục', 'Điều chỉnh chuyển động máy'],
}
export function Assistant() {
  const d = useDesk(),
    [q, Q] = useState(''),
    [op, O] = useState(''),
    [review, R] = useState(false),
    [proposal, P] = useState<Task | null>(null),
    [body, B] = useState(''),
    [diff, setDiff] = useState<ProposalChanges | null>(null),
    [diffLoading, setDiffLoading] = useState(false),
    [undoTaskId, setUndoTaskId] = useState('')
  const config = d.home.settings,
    con = d.home.agents[config.provider],
    role = review ? 'quality' : d.mod
  const recent = d.tasks.filter(
    (t) =>
      t.kind === 'agent' &&
      t.params.role === role &&
      t.params.chapter_id === d.cid,
  )
  const busy = d.tasks.some((t) => ['pending', 'running'].includes(t.status))
  const session = d.w.sessions[role]
  const ask = () =>
    d.run(async () => {
      await d.task({
        kind: 'agent',
        role,
        provider: config.provider,
        model: config.model,
        instruction: [op, q].filter(Boolean).join('\n'),
        segment_id: d.segmentId,
        selection: d.selection,
      })
      Q('')
    })
  return (
    <aside className="assistant">
      <div className="aside-heading">
        <Bot size={18} />
        <h3>Trợ lý AI</h3>
        <button
          className="icon"
          aria-label="Kết nối AI Agent"
          onClick={() => d.dialog('agents')}
        >
          <Settings2 size={15} />
        </button>
      </div>
      <div className="assistant-body">
        <div className="agent-line">
          <i className={'dot ' + (con.ready ? 'ok' : '')} />
          {providers[config.provider]}
        </div>
        <div className="session-actions">
          <button
            disabled={busy || !con.ready}
            onClick={() =>
              d.run(async () => {
                if (session && !confirm('Tạo phiên mới cho vai trò này?'))
                  return
                await d.save()
                await api('work/session', {
                  role,
                  provider: config.provider,
                  model: config.model,
                  reset: true,
                })
                d.setW(await api('work/read'))
                d.notice('Đã tạo phiên mới.')
              })
            }
          >
            <RotateCcw />
            Tạo phiên mới
          </button>
          <button
            disabled={!session || busy}
            title={session?.thread_id}
            onClick={() => {
              Q('Tiếp tục công việc đang thực hiện.')
              document.getElementById('ask-agent')?.focus()
            }}
          >
            <History />
            Tiếp tục phiên
          </button>
        </div>
        <Field label="Yêu cầu sáng tác">
          <select value={op} onChange={(e) => O(e.target.value)}>
            <option value="">Trao đổi tự do</option>
            {actions[d.mod].map((v) => (
              <option key={v}>{v}</option>
            ))}
          </select>
        </Field>
        <label className="check">
          <input
            checked={review}
            type="checkbox"
            onChange={(e) => R(e.target.checked)}
          />
          Đánh giá nhất quán
        </label>
        <div className="conversation">
          {recent
            .slice(0, 5)
            .reverse()
            .map((t) => (
              <article key={t.id}>
                <small>
                  {String(t.params.instruction || 'Yêu cầu')} ·{' '}
                  {stamp(t.created)}
                </small>
                <p>{String(t.result?.proposal?.reply || t.message)}</p>
                {t.status === 'running' && t.stream && <pre>{t.stream}</pre>}
                {t.review && (
                  <small>
                    {t.review === 'accepted' ? 'Đã chấp nhận' : 'Đã bỏ qua'}
                  </small>
                )}
                {!t.review &&
                  t.result?.proposal &&
                  Object.keys(t.result.proposal).some((k) => k !== 'reply') && (
                    <button
                      onClick={() => {
                        P(t)
                        B(JSON.stringify(t.result!.proposal, null, 2))
                        setDiff(null)
                        setDiffLoading(true)
                        api<ProposalChanges>('work/task/' + t.id + '/changes')
                          .then((res) => setDiff(res))
                          .catch(() => setDiff(null))
                          .finally(() => setDiffLoading(false))
                      }}
                    >
                      Duyệt đề xuất
                    </button>
                  )}
              </article>
            ))}
        </div>
      </div>
      <div className="composer">
        {!con.ready && (
          <button className="link" onClick={() => d.dialog('agents')}>
            Kết nối Agent để tiếp tục
          </button>
        )}
        {d.selection && <small>Đã chọn {d.selection.length} ký tự</small>}
        <textarea
          id="ask-agent"
          value={q}
          placeholder="Nhắn cho trợ lý…"
          onChange={(e) => Q(e.target.value)}
          onKeyDown={(e) => {
            if (
              e.key === 'Enter' &&
              e.ctrlKey &&
              con.ready &&
              !busy &&
              (q || op)
            ) {
              e.preventDefault()
              ask()
            }
          }}
        />
        <button
          className="primary"
          disabled={!con.ready || busy || !(q.trim() || op)}
          onClick={ask}
        >
          <Send />
          Gửi yêu cầu
        </button>
      </div>
      {undoTaskId && (
        <div className="undo-banner">
          <span>Đã áp dụng đề xuất của trợ lý.</span>
          <button
            onClick={() =>
              d.run(async () => {
                const next = await api('work/task/' + undoTaskId + '/undo', {})
                d.setW(next)
                setUndoTaskId('')
                d.notice('Đã hoàn tác đề xuất vừa áp dụng.')
              })
            }
          >
            <RotateCcw size={14} />
            Hoàn tác
          </button>
        </div>
      )}
      {proposal && (
        <Modal title="Xem thay đổi trợ lý đề xuất" close={() => P(null)} wide>
          {diffLoading && <p className="muted">Đang phân tích các thay đổi…</p>}
          {diff && (
            <div className="proposal-diff-list">
              <p className="proposal-summary">{diff.summary}</p>
              {diff.impact_summary && (
                <p className="proposal-impact">{diff.impact_summary}</p>
              )}
              {diff.changes.map((ch) => (
                <div className="proposal-diff-card" key={ch.id}>
                  <div className="proposal-diff-head">
                    <strong>{ch.title}</strong>
                    <span className="pill">{ch.domain_label}</span>
                  </div>
                  {ch.before && (
                    <div className="diff-before">
                      <span>Trước</span>
                      <p>{ch.before}</p>
                    </div>
                  )}
                  {ch.after && (
                    <div className="diff-after">
                      <span>Đề xuất mới</span>
                      <p>{ch.after}</p>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
          <details className="advanced-disclosure">
            <summary>Chỉnh dữ liệu kỹ thuật (nâng cao)</summary>
            <textarea
              aria-label="Nội dung đề xuất"
              className="json"
              value={body}
              onChange={(e) => B(e.target.value)}
            />
          </details>
          <footer>
            <button
              onClick={() =>
                d.run(async () => {
                  await api('work/task/' + proposal.id + '/reject', {})
                  P(null)
                  d.notice('Đã bỏ qua đề xuất.')
                })
              }
            >
              Bỏ qua
            </button>
            <button
              className="primary"
              onClick={() =>
                d.run(async () => {
                  let parsed
                  try {
                    parsed = JSON.parse(body)
                  } catch {
                    throw Error('Nội dung JSON không hợp lệ.')
                  }
                  const w = await d.save()
                  if (w) {
                    const next = await api('work/task/' + proposal.id + '/accept', {
                      revision: w.revision,
                      proposal: parsed,
                    })
                    d.setW(next)
                    if (next.undo_available) setUndoTaskId(proposal.id)
                  }
                  P(null)
                })
              }
            >
              <Check />
              Chấp nhận
            </button>
          </footer>
        </Modal>
      )}
    </aside>
  )
}
export const statuses: Record<string, string> = {
  pending: 'Đang chờ',
  running: 'Đang chạy',
  completed: 'Hoàn thành',
  failed: 'Thất bại',
  waiting: 'Đang chờ cấu hình hoặc hạn mức',
  cancelled: 'Đã hủy',
  interrupted: 'Gián đoạn',
  outdated: 'Cần cập nhật',
}
export function Jobs() {
  const d = useDesk(),
    [log, L] = useState<string | null>(null),
    [expanded, E] = useState(false)
  return (
    <section className={'jobs ' + (expanded ? 'expanded' : '')}>
      <button className="job-heading" onClick={() => E(!expanded)}>
        <MessageSquareText size={15} />
        Tác vụ và nhật ký <span>{d.tasks.length}</span>
        <ChevronDown size={15} />
      </button>
      {(expanded ? d.tasks : d.tasks.slice(0, 1)).map((t) => (
        <div className="job-row" key={t.id}>
          <span className={'indicator ' + t.status} />
          <div>
            <strong>
              {{
                agent: 'Trợ lý AI',
                media: 'Tạo tài nguyên',
                render: 'Kết xuất',
              }[t.kind] || 'Sản xuất'}
            </strong>
            <small>
              {statuses[t.status]} · {t.message}
            </small>
            {['pending', 'running'].includes(t.status) && (
              <progress value={t.progress} max={100} />
            )}
          </div>
          {['pending', 'running'].includes(t.status) && (
            <button
              onClick={() =>
                d.run(() => api('work/task/' + t.id + '/cancel', {}))
              }
            >
              <Square />
              Hủy
            </button>
          )}
          {[
            'failed',
            'waiting',
            'interrupted',
            'cancelled',
            'outdated',
          ].includes(t.status) && (
            <button
              onClick={() =>
                d.run(async () => {
                  await d.task({ ...t.params, retry_of: t.id })
                })
              }
            >
              Thử lại
            </button>
          )}
          <button
            onClick={() =>
              d.run(async () => {
                const r = await api('work/task/' + t.id + '/log')
                L(
                  [
                    stamp(t.created),
                    ...t.events,
                    t.message,
                    r.log || '',
                    t.result?.path || '',
                  ]
                    .filter(Boolean)
                    .join('\n'),
                )
              })
            }
          >
            Nhật ký
          </button>
        </div>
      ))}
      {expanded && !d.tasks.length && <small>Chưa có tác vụ.</small>}
      {log !== null && (
        <Modal title="Nhật ký tác vụ" close={() => L(null)} wide>
          <pre>{log}</pre>
        </Modal>
      )}
    </section>
  )
}
