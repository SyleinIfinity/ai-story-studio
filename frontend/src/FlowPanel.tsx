import { useState } from 'react'
import { useDesk } from './context'
import { api, mediaUrl, type FlowRequest, type Workspace } from './types'
import { Field } from './ui'

export function FlowPanel({
  target,
  regenerate,
}: {
  target: Record<string, unknown>
  regenerate: boolean
}) {
  const d = useDesk()
  const book = d.w.content.production
  const [limits, setLimits] = useState(book.limits)
  const [balance, setBalance] = useState('')
  const [medium, setMedium] = useState('image')
  const [estimate, setEstimate] = useState(0)
  const rows = book.requests.filter((r) => r.target[0] === d.cid)
  const pending = rows.filter((r) => r.status === 'pending')
  const reserved = book.requests.reduce(
    (n, r) => n + (r.actual ?? r.estimate),
    0,
  )
  const update = (route: string, body: object) =>
    d.run(async () => {
      const w = await d.save()
      if (w)
        d.setW(
          await api<Workspace>('work/flow/' + route, {
            ...body,
            revision: w.revision,
          }),
        )
    })
  const copy = (text: string) =>
    d.run(async () => {
      await navigator.clipboard.writeText(text)
      d.notice('Đã sao chép chỉ dẫn.')
    })
  const finish = (r: FlowRequest, rejected: boolean) =>
    d.run(async () => {
      const w = await d.save()
      if (!w) return
      const file = rejected ? {} : await api('pick', { kind: 'media' })
      if (!rejected && !file.grant) return
      const cost = prompt(
        'Tín dụng thực tế theo Flow (bỏ trống nếu chưa biết)',
        '',
      )
      if (cost === null) return
      if (cost.trim() && !/^\d+$/.test(cost.trim()))
        throw Error('Nhập số tín dụng nguyên không âm.')
      const license = rejected
        ? ''
        : prompt('Nguồn hoặc giấy phép của tệp', 'Google Flow')
      if (license === null) return
      d.setW(
        await api('work/flow/result/' + r.id, {
          revision: w.revision,
          grant: file.grant || '',
          rejected,
          actual: cost.trim() ? Number(cost) : null,
          license,
        }),
      )
    })
  return (
    <section>
      <details>
        <summary>Hạn mức của dự án</summary>
        {Object.entries({
          images: 'Số lượt tạo ảnh',
          motion: 'Số lượt tạo video',
          credits: 'Tín dụng Flow',
          attempts: 'Số lần thử mỗi tài nguyên',
        }).map(([k, v]) => (
          <Field key={k} label={v}>
            <input
              type="number"
              min={k === 'attempts' ? 1 : 0}
              value={limits[k]}
              onChange={(e) =>
                setLimits({ ...limits, [k]: Number(e.target.value) })
              }
            />
          </Field>
        ))}
        <Field label="Số dư Flow vừa tra cứu (tùy chọn)">
          <input
            type="number"
            min="0"
            value={balance}
            onChange={(e) => setBalance(e.target.value)}
          />
        </Field>
        <button
          onClick={() => {
            update(
              'limits',
              balance === ''
                ? { limits }
                : { limits, manual_balance: Number(balance) },
            )
            setBalance('')
          }}
        >
          Lưu hạn mức
        </button>
      </details>
      <p>
        Ngân sách dự án còn {book.limits.credits - reserved} tín dụng (gồm các
        khoản dự trù).
      </p>
      {book.manual_balance !== null && (
        <p>
          Số dư tài khoản ước tính từ lần nhập gần nhất ·{' '}
          {book.manual_balance + book.balance_baseline - reserved} tín dụng
        </p>
      )}
      <Field label="Tài nguyên cần tạo">
        <select value={medium} onChange={(e) => setMedium(e.target.value)}>
          <option value="image">Ảnh minh họa</option>
          <option value="video">Video chuyển động AI</option>
        </select>
      </Field>
      <Field label="Tín dụng dự kiến cho một đầu ra theo Flow">
        <input
          type="number"
          min="0"
          value={estimate}
          onChange={(e) => setEstimate(Number(e.target.value))}
        />
      </Field>
      <a
        href="https://labs.google/fx/tools/flow"
        target="_blank"
        rel="noreferrer"
      >
        Mở Google Flow
      </a>
      <button
        onClick={() =>
          d.run(async () => {
            const w = await d.save()
            if (!w) return
            const batch = {
              ...target,
              chapter_id: d.cid,
              revision: w.revision,
              medium,
              estimate,
              regenerate,
            }
            const quote = await api<{ count: number; credits: number }>(
              'work/flow/quote',
              batch,
            )
            if (
              quote.credits &&
              !confirm(
                `Duyệt tổng cộng ${quote.credits} tín dụng cho ${quote.count} đầu ra trong lô này?`,
              )
            )
              return
            d.setW(
              await api('work/flow/batch', {
                ...batch,
                approved: quote.credits > 0,
                approved_budget: quote.credits,
              }),
            )
          })
        }
      >
        Chuẩn bị lô thủ công
      </button>
      {pending.length > 0 && (
        <button
          onClick={() =>
            copy(pending.map((r) => r.title + '\n' + r.prompt).join('\n\n'))
          }
        >
          Sao chép cả lô
        </button>
      )}
      {rows
        .slice()
        .reverse()
        .map((r) => (
          <details key={r.id} open={r.status === 'pending'}>
            <summary>
              {r.title} ·{' '}
              {r.status === 'pending'
                ? 'Chờ nhập tệp'
                : r.status === 'accepted'
                  ? 'Đã nhận'
                  : 'Đã từ chối'}{' '}
              · lần {r.attempt}
            </summary>
            <p>{r.prompt}</p>
            {r.references.map((id) => (
              <img
                key={id}
                width="96"
                src={mediaUrl(d.w, id)}
                alt="Ảnh tham chiếu"
              />
            ))}
            <p>
              {r.actual === null ? 'Dự trù' : 'Thực tế đã nhập'} ·{' '}
              {r.actual ?? r.estimate} tín dụng
            </p>
            {r.status === 'pending' && (
              <div className="controls">
                <button onClick={() => copy(r.prompt)}>Sao chép chỉ dẫn</button>
                <button onClick={() => finish(r, false)}>
                  Nhận tệp tải về
                </button>
                <button onClick={() => finish(r, true)}>
                  Từ chối lượt này
                </button>
              </div>
            )}
          </details>
        ))}
    </section>
  )
}
