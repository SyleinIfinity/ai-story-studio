import { useState } from 'react'
import {
  Clapperboard,
  Film,
  FolderOpen,
  Play,
  Settings2,
  SlidersHorizontal,
  Sparkles,
  BookOpen,
} from 'lucide-react'
import { formatClock, type Home } from '../types'

interface Props {
  home: Home
  busy: boolean
  onQuickStart: (title: string, idea: string, kind: 'OneShot' | 'Series') => void
  onOpenFolder: () => void
  onOpenRecent: (path: string, autoplay?: boolean) => void
  onStartSample: () => void
  onOpenSettings: () => void
  onSwitchExpert: () => void
}

export function CreatorHome({
  home,
  busy,
  onQuickStart,
  onOpenFolder,
  onOpenRecent,
  onStartSample,
  onOpenSettings,
  onSwitchExpert,
}: Props) {
  const [title, setTitle] = useState('')
  const [idea, setIdea] = useState('')
  const [kind, setKind] = useState<'OneShot' | 'Series'>('OneShot')

  const canStart = idea.trim().length > 0 && !busy

  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!canStart) return
    onQuickStart(title.trim(), idea.trim(), kind)
  }

  return (
    <div className="cr-shell cr-home-shell">
      <header className="cr-topbar">
        <div className="cr-brand">
          <span className="cr-brand-mark" aria-hidden="true">
            <Clapperboard size={18} />
          </span>
          <span className="cr-brand-name">AI Story Studio</span>
        </div>
        <div className="cr-topbar-actions">
          <button
            type="button"
            className="cr-btn cr-btn-ghost"
            disabled={busy}
            onClick={onOpenFolder}
          >
            <FolderOpen size={16} />
            Mở dự án
          </button>
          <button
            type="button"
            className="cr-btn cr-btn-ghost"
            onClick={onOpenSettings}
          >
            <Settings2 size={16} />
            Cài đặt
          </button>
          <button
            type="button"
            className="cr-btn cr-btn-ghost"
            onClick={onSwitchExpert}
          >
            <SlidersHorizontal size={16} />
            Công cụ nâng cao
          </button>
        </div>
      </header>

      <main className="cr-home-main">
        <section className="cr-starter" aria-label="Bắt đầu phim mới">
          <div className="cr-starter-copy">
            <h1>Viết câu chuyện của bạn, biến thành phim.</h1>
            <p className="cr-lead">
              Nhập ý tưởng hoặc dán vài đoạn truyện tiếng Việt. Ứng dụng tự chia cảnh,
              tạo giọng đọc tự nhiên, căn phụ đề và xuất thành phim ngay trên máy.
            </p>
            <div className="cr-starter-alt">
              <button
                type="button"
                className="cr-btn cr-btn-subtle"
                disabled={busy}
                onClick={onStartSample}
              >
                <BookOpen size={15} />
                Thử dự án mẫu
              </button>
              <button
                type="button"
                className="cr-btn cr-btn-subtle"
                disabled={busy}
                onClick={onOpenFolder}
              >
                <FolderOpen size={15} />
                Mở thư mục có sẵn
              </button>
            </div>
            <p className="cr-reassurance">
              Giọng đọc tiếng Việt, phụ đề và xuất video chạy hoàn toàn trên máy tính của bạn.
              Không khóa tính năng xuất phim và không phát sinh chi phí.
            </p>
          </div>

          <form className="cr-starter-form" onSubmit={submit}>
            <div className="cr-field">
              <label htmlFor="cr-idea">Nội dung câu chuyện hoặc ý tưởng</label>
              <textarea
                id="cr-idea"
                rows={4}
                value={idea}
                onChange={(e) => setIdea(e.target.value)}
                placeholder="Ví dụ: Đêm mưa cuối thu, tiếng gõ cửa vang lên từ mái hiên cũ. Minh cầm đèn bước ra nhưng ngoài sân chỉ còn lại một chiếc ô ướt đẫm..."
              />
            </div>

            <div className="cr-starter-row">
              <div className="cr-field cr-field-grow">
                <label htmlFor="cr-title">Tên phim (tùy chọn)</label>
                <input
                  id="cr-title"
                  type="text"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Tự đặt theo câu chuyện nếu để trống"
                />
              </div>
              <div className="cr-field cr-field-compact">
                <label htmlFor="cr-kind">Định dạng</label>
                <select
                  id="cr-kind"
                  value={kind}
                  onChange={(e) => setKind(e.target.value as 'OneShot' | 'Series')}
                >
                  <option value="OneShot">Phim ngắn (1 tập)</option>
                  <option value="Series">Nhiều tập</option>
                </select>
              </div>
            </div>

            <div className="cr-starter-submit">
              <button
                type="submit"
                className="cr-btn cr-btn-primary cr-btn-lg"
                disabled={!canStart}
              >
                <Sparkles size={16} />
                {busy ? 'Đang chuẩn bị phim…' : 'Tạo phim từ ý tưởng này'}
              </button>
            </div>
          </form>
        </section>

        <section className="cr-library" aria-label="Phim của tôi">
          <div className="cr-section-head">
            <h2>Phim của tôi</h2>
            <span className="cr-meta-count">
              {home.recent.length > 0
                ? `${home.recent.length} dự án gần đây`
                : 'Chưa có phim nào'}
            </span>
          </div>

          {home.recent.length === 0 ? (
            <div className="cr-empty-library">
              <Film size={24} aria-hidden="true" />
              <div>
                <strong>Chưa có phim nào trong thư viện</strong>
                <p>
                  Nhập câu chuyện ở khung phía trên hoặc thử dự án mẫu để xem cách phim được dựng tự động.
                </p>
              </div>
            </div>
          ) : (
            <div className="cr-film-grid">
              {home.recent.map((item, idx) => {
                const summary = item.recent_summary
                const hasExport = Boolean(summary?.has_export)
                const dur = summary?.export_duration_sec
                  ? formatClock(summary.export_duration_sec)
                  : ''
                const scenes = summary?.scene_count || 0
                const thumb = summary?.cover_url || `/api/recent/thumb?index=${idx}`

                return (
                  <article className="cr-film-card" key={item.path}>
                    <button
                      type="button"
                      className="cr-film-poster"
                      onClick={() => onOpenRecent(item.path, false)}
                      aria-label={`Mở phim ${item.title}`}
                    >
                      <img
                        src={thumb}
                        alt={item.title}
                        onError={(e) => {
                          ;(e.currentTarget as HTMLImageElement).style.display = 'none'
                        }}
                      />
                      <span className="cr-film-poster-fallback" aria-hidden="true">
                        <Film size={26} />
                      </span>
                      {dur && <span className="cr-duration-tag">{dur}</span>}
                    </button>

                    <div className="cr-film-info">
                      <button
                        type="button"
                        className="cr-film-title-btn"
                        onClick={() => onOpenRecent(item.path, false)}
                      >
                        {item.title}
                      </button>
                      <div className="cr-film-meta">
                        <span>{scenes > 0 ? `${scenes} cảnh` : item.kind === 'Series' ? 'Nhiều tập' : 'Phim ngắn'}</span>
                        {summary?.draft_changed && <span className="cr-tag-draft">Có sửa mới</span>}
                        <span className={hasExport ? 'cr-tag-ready' : 'cr-tag-draft'}>
                          {hasExport
                            ? (dur ? `Đã xuất · ${dur}` : summary?.export_label || 'Đã có bản phim')
                            : 'Đang làm dở'}
                        </span>
                      </div>
                      <div className="cr-film-actions">
                        {hasExport ? (
                          <>
                            <button
                              type="button"
                              className="cr-btn cr-btn-primary cr-btn-sm"
                              disabled={busy}
                              onClick={() => onOpenRecent(item.path, true)}
                            >
                              <Play size={14} />
                              Xem phim
                            </button>
                            <button
                              type="button"
                              className="cr-btn cr-btn-ghost cr-btn-sm"
                              disabled={busy}
                              onClick={() => onOpenRecent(item.path, false)}
                            >
                              Chỉnh sửa
                            </button>
                          </>
                        ) : (
                          <button
                            type="button"
                            className="cr-btn cr-btn-subtle cr-btn-sm"
                            disabled={busy}
                            onClick={() => onOpenRecent(item.path, false)}
                          >
                            Tiếp tục làm phim
                          </button>
                        )}
                      </div>
                    </div>
                  </article>
                )
              })}
            </div>
          )}
        </section>
      </main>
    </div>
  )
}
