import { useEffect, useRef, useState, type ReactNode } from 'react'
import {
  X,
  FilePenLine,
  AudioLines,
  Clapperboard,
  FolderOpen,
  ArrowUpRight,
  Plus,
  Clock3,
  Folder,
  ChevronRight,
  LibraryBig,
} from 'lucide-react'
import { type Home, type Studio, names, stamp, genres } from './types'
export const studioIcons = {
  story: FilePenLine,
  audio: AudioLines,
  visual: Clapperboard,
}
export function Modal({
  title,
  children,
  close,
  wide = false,
}: {
  title: string
  children: ReactNode
  close: () => void
  wide?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = ref.current
    d?.showModal()
    return () => d?.close()
  }, [])
  return (
    <dialog
      ref={ref}
      className={wide ? 'wide' : ''}
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
    >
      <header>
        <h2>{title}</h2>
        <button className="icon" aria-label="Đóng" onClick={close}>
          <X size={18} />
        </button>
      </header>
      <div className="dialog-body">{children}</div>
    </dialog>
  )
}
export function Field({
  label,
  children,
}: {
  label: string
  children: ReactNode
}) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
    </label>
  )
}
export function JsonEdit({
  value,
  onSave,
  label = 'Chỉnh sửa dữ liệu',
}: {
  value: unknown
  onSave: (v: any) => void
  label?: string
}) {
  const [open, setOpen] = useState(false),
    [str, setStr] = useState(''),
    [error, setError] = useState('')
  return (
    <>
      <button
        onClick={() => {
          setStr(JSON.stringify(value, null, 2))
          setOpen(true)
          setError('')
        }}
      >
        {label}
      </button>
      {open && (
        <Modal title={label} close={() => setOpen(false)} wide>
          <textarea
            className="json"
            value={str}
            onChange={(e) => setStr(e.target.value)}
          />
          {error && <p role="alert">{error}</p>}
          <footer>
            <button
              className="primary"
              onClick={() => {
                try {
                  const data = JSON.parse(str)
                  onSave(data)
                  setOpen(false)
                } catch {
                  setError('Cấu trúc JSON không hợp lệ.')
                }
              }}
            >
              Áp dụng
            </button>
          </footer>
        </Modal>
      )}
    </>
  )
}
export function Motif({ studio }: { studio: Studio }) {
  return (
    <svg
      className={'motif ' + studio}
      viewBox="0 0 280 78"
      aria-hidden="true"
      preserveAspectRatio="xMidYMid slice"
    >
      <defs>
        <pattern
          id={'dots' + studio}
          width="12"
          height="12"
          patternUnits="userSpaceOnUse"
        >
          <circle cx="1" cy="1" r=".7" fill="currentColor" opacity=".33" />
        </pattern>
      </defs>
      <rect width="280" height="78" fill={'url(#dots' + studio + ')'} />
      {studio === 'story' ? (
        <g
          transform="translate(70,10) rotate(-7 70 35)"
          fill="none"
          stroke="currentColor"
        >
          <rect x="8" y="8" width="131" height="67" rx="4" opacity=".28" />
          <rect x="16" width="131" height="73" rx="4" fill="#263b34" />
          <path
            d="M31 15h55m-55 9h99m-99 8h81m-81 8h91m-91 8h46"
            opacity=".75"
            strokeWidth="2"
          />
          <path d="m113 44 23-23 5 5-23 23-8 3z" fill="currentColor" />
        </g>
      ) : studio === 'audio' ? (
        <g fill="currentColor">
          {Array.from({ length: 85 }, (_, i) => {
            const h =
              3 +
              Math.abs(Math.sin(i * 1.61) * Math.cos(i / 5.7)) *
                44 *
                (0.35 + 0.65 * Math.sin((i / 85) * Math.PI))
            return (
              <rect
                key={i}
                x={12 + i * 3}
                y={39 - h / 2}
                width="1.8"
                height={h}
                rx=".9"
              />
            )
          })}
          <path d="M0 39h280" stroke="currentColor" opacity=".25" />
        </g>
      ) : (
        <g transform="translate(38,8) rotate(-4 100 35)" stroke="currentColor">
          <rect x="0" y="0" width="217" height="60" rx="4" fill="#282f41" />
          {[
            5, 15, 25, 35, 45, 55, 65, 75, 85, 95, 105, 115, 125, 135, 145, 155,
            165, 175, 185, 195, 205,
          ].map((x) => (
            <g key={x} fill="currentColor" opacity=".55">
              <rect x={x} y="4" width="5" height="3" />
              <rect x={x} y="53" width="5" height="3" />
            </g>
          ))}
          {[8, 77, 146].map((x, i) => (
            <g key={x}>
              <rect x={x} y="11" width="63" height="37" rx="1" fill="#374058" />
              <path
                d={`M${x + 1} 47l21-20 12 10 12-15 16 14v11z`}
                fill="currentColor"
                opacity={0.28 + i * 0.12}
              />
              <circle cx={x + 14} cy="22" r="3" fill="currentColor" />
            </g>
          ))}
        </g>
      )}
    </svg>
  )
}
const descriptions = {
  story: 'Bản thảo, nhân vật và phân đoạn',
  audio: 'Lời kể, hội thoại và nhạc nền',
  visual: 'Phân cảnh, timeline và kết xuất',
}
export function Welcome({
  home,
  create,
  open,
  recent,
  studio,
  sample,
}: {
  home: Home | null
  create: () => void
  open: () => void
  recent: (s: string) => void
  studio: (s: Studio) => void
  sample: (s: string) => void
}) {
  return (
    <div className="welcome">
      <section className="hero">
        <img
          src="/art/corridor.webp"
          alt="Hành lang trường học nhìn ra núi trong ánh chiều"
        />
        <div className="hero-content">
          <h1>Không gian sáng tác</h1>
          <p>Chọn thư mục dự án để bắt đầu sáng tác và dựng phim.</p>
          <div className="actions">
            <button className="primary" onClick={create}>
              <Plus />
              Tạo dự án mới
            </button>
            <button className="hero-open" onClick={open}>
              <FolderOpen />
              Mở dự án
            </button>
          </div>
        </div>
      </section>
      <section>
        <div className="section-title">
          <h2>Studio sản xuất</h2>
        </div>
        <div className="studio-grid">
          {(Object.keys(names) as Studio[]).map((s, i) => {
            const Icon = studioIcons[s]
            return (
              <button
                className={'studio-card ' + s}
                key={s}
                onClick={() => studio(s)}
              >
                <Motif studio={s} />
                <div className="card-content">
                  <span className="stage-icon">
                    <Icon size={17} />
                  </span>
                  <span>
                    <strong>{names[s]}</strong>
                    <small>{descriptions[s]}</small>
                  </span>
                  <ChevronRight size={16} />
                </div>
                <span className="step">0{i + 1}</span>
              </button>
            )
          })}
        </div>
      </section>
      <section id="recent">
        <div className="section-title">
          <h2>Dự án gần đây</h2>
          <button className="link" onClick={open}>
            <FolderOpen size={15} />
            Mở thư mục
          </button>
        </div>
        {home?.recent.length ? (
          <div className="recent-list">
            {home.recent.map((r) => (
              <button key={r.path} onClick={() => recent(r.path)}>
                <Folder />
                <span>
                  <strong>{r.title}</strong>
                  <small>{r.path}</small>
                </span>
                <em>{r.kind}</em>
                <small>{stamp(r.opened)}</small>
                <ChevronRight size={15} />
              </button>
            ))}
          </div>
        ) : (
          <div className="empty-recent">
            <span className="empty-icon">
              <Clock3 />
            </span>
            <div>
              <strong>Chưa có dự án gần đây</strong>
              <small>Các dự án bạn mở sẽ xuất hiện tại đây.</small>
            </div>
          </div>
        )}
      </section>
      <section>
        <div className="section-title">
          <h2>Dự án mẫu</h2>
        </div>
        <div className="sample-grid">
          {['Tiếng chuông cuối hành lang', 'Sổ tay mùa mưa'].map((t, i) => (
            <button
              className="sample"
              key={t}
              onClick={() => sample(i ? 'Series' : 'OneShot')}
            >
              <span className={'sample-icon s' + i}>
                {i ? <LibraryBig /> : <Clapperboard />}
              </span>
              <span>
                <strong>{t}</strong>
                <small>
                  {i
                    ? 'Series · Bí ẩn · 2 chương'
                    : 'OneShot · Kinh dị học đường'}
                </small>
              </span>
              <ArrowUpRight size={16} />
            </button>
          ))}
        </div>
      </section>
    </div>
  )
}
export function CreateForm({
  path,
  template,
  submit,
}: {
  path: string
  template: string
  submit: (d: object) => void
}) {
  const [title, setTitle] = useState(
      template === 'Series'
        ? 'Sổ tay mùa mưa'
        : template
          ? 'Tiếng chuông cuối hành lang'
          : '',
    ),
    [kind, setKind] = useState(template || 'OneShot'),
    [lang, setLang] = useState('Tiếng Việt'),
    [genre, setGenre] = useState('Kinh dị'),
    [idea, setIdea] = useState(''),
    [sub, setSub] = useState(false)
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        submit({
          title,
          kind,
          language: lang,
          metadata: { genre, idea },
          sample: !!template,
          subfolder: sub,
        })
      }}
    >
      <Field label="Thư mục dự án">
        <output>{path}</output>
      </Field>
      <Field label="Tên dự án">
        <input
          autoFocus
          required
          maxLength={200}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
        />
      </Field>
      <div className="pair">
        <Field label="Loại truyện">
          <select
            disabled={!!template}
            value={kind}
            onChange={(e) => setKind(e.target.value)}
          >
            <option>OneShot</option>
            <option>Series</option>
          </select>
        </Field>
        <Field label="Ngôn ngữ">
          <select
            value={lang}
            disabled={!!template}
            onChange={(e) => setLang(e.target.value)}
          >
            {['Tiếng Việt', 'English', 'Français', '日本語', '中文'].map(
              (v) => (
                <option key={v}>{v}</option>
              ),
            )}
          </select>
        </Field>
      </div>
      {!template && (
        <>
          <Field label="Thể loại chính">
            <select value={genre} onChange={(e) => setGenre(e.target.value)}>
              {genres.map((g) => (
                <option key={g}>{g}</option>
              ))}
            </select>
          </Field>
          <Field label="Ý tưởng">
            <textarea value={idea} onChange={(e) => setIdea(e.target.value)} />
          </Field>
        </>
      )}
      <label className="check">
        <input
          type="checkbox"
          checked={sub}
          onChange={(e) => setSub(e.target.checked)}
        />
        Tạo thư mục con theo tên dự án
      </label>
      <footer>
        <button className="primary">
          <Plus size={16} />
          Tạo dự án
        </button>
      </footer>
    </form>
  )
}
