import { useState } from 'react'
import {
  BookOpen,
  ChevronDown,
  ChevronUp,
  Clapperboard,
  FileText,
  Film,
  FolderOpen,
  GraduationCap,
  Image as ImageIcon,
  Lightbulb,
  Play,
  Settings2,
  SlidersHorizontal,
  Sparkles,
} from 'lucide-react'
import {
  formatClock,
  type AnimationMode,
  type AspectRatio,
  type ContentType,
  type Home,
  type InputMode,
  type NarrationMode,
  type VisualStylePreset,
} from '../types'

export interface QuickStartOptions {
  title: string
  text: string
  kind: 'OneShot' | 'Series'
  content_type: ContentType
  input_mode: InputMode
  aspect_ratio: AspectRatio
  narration_mode: NarrationMode
  animation_mode: AnimationMode
  visual_style_preset: VisualStylePreset
  target_duration_sec: number
}

interface Props {
  home: Home
  busy: boolean
  onQuickStart: (opts: QuickStartOptions) => void
  onOpenFolder: () => void
  onOpenRecent: (path: string, autoplay?: boolean) => void
  onStartSample: () => void
  onOpenSettings: () => void
  onSwitchExpert: () => void
}

interface StarterModeConfig {
  id: InputMode
  label: string
  icon: typeof Lightbulb
  contentType: ContentType
  narrationMode: NarrationMode
  animationMode: AnimationMode
  stylePreset: VisualStylePreset
  fieldLabel: string
  placeholder: string
  ctaLabel: string
  helper: string
}

const STARTER_MODES: StarterModeConfig[] = [
  {
    id: 'idea',
    label: 'Từ ý tưởng',
    icon: Lightbulb,
    contentType: 'story',
    narrationMode: 'narrator',
    animationMode: 'camera',
    stylePreset: 'cinematic_realistic',
    fieldLabel: 'Ý tưởng hoặc chủ đề video của bạn',
    placeholder:
      'Ví dụ: Một tàu ngầm nghiên cứu dưới rãnh Mariana bất ngờ thu được tín hiệu nhịp tim phát ra từ một trạm bỏ hoang…',
    ctaLabel: 'Tạo dự án từ ý tưởng',
    helper: 'Ý tưởng sẽ được lưu riêng để AI phát triển thành kịch bản chi tiết trước khi thu giọng.',
  },
  {
    id: 'script',
    label: 'Từ kịch bản sẵn',
    icon: FileText,
    contentType: 'story',
    narrationMode: 'mixed',
    animationMode: 'camera',
    stylePreset: 'auto',
    fieldLabel: 'Dán kịch bản hoặc câu chuyện đã viết',
    placeholder:
      'Ví dụ:\nCảnh 1 — Bến tàu đêm\nNgười kể: Gió biển thổi rát mặt.\nMinh: Tín hiệu phát lại rồi!',
    ctaLabel: 'Chia cảnh & làm phim',
    helper: 'Giữ nguyên lời bạn viết, tự tách từng cảnh và phân biệt lời kể với lời thoại.',
  },
  {
    id: 'educational_brief',
    label: 'Giải thích / Giáo dục',
    icon: GraduationCap,
    contentType: 'explainer',
    narrationMode: 'narrator',
    animationMode: 'off',
    stylePreset: 'editorial_infographic',
    fieldLabel: 'Nội dung bài giải thích hoặc dàn ý kiến thức',
    placeholder:
      'Ví dụ:\nPhần 1: Ánh sáng mặt trời có đủ màu sắc.\nPhần 2: Tán xạ Rayleigh khiến tia xanh lan tỏa khắp bầu trời…',
    ctaLabel: 'Tạo video giải thích',
    helper: 'Không tự chế nhân vật hay hội thoại. Dùng đồ họa giải thích rõ nét kèm giọng đọc truyền cảm.',
  },
  {
    id: 'visual_only',
    label: 'Video không lời',
    icon: ImageIcon,
    contentType: 'visual_only',
    narrationMode: 'none',
    animationMode: 'camera',
    stylePreset: 'cinematic_realistic',
    fieldLabel: 'Mô tả từng khung hình / nhịp hình ảnh (mỗi dòng 1 khung)',
    placeholder:
      'Ví dụ:\nPhố cổ lên đèn sau cơn mưa, mặt đường phản chiếu ánh vàng\nHơi nóng bốc lên từ gánh phở đêm bên góc tường rêu\nDòng xe lướt qua cầu dài thành vệt sáng ấm',
    ctaLabel: 'Tạo video hình ảnh',
    helper: 'Bỏ qua thu giọng đọc và lip-sync. Tập trung vào khung hình, chuyển động máy quay và nhạc nền.',
  },
]

const ASPECT_OPTIONS: { id: AspectRatio; label: string; sub: string }[] = [
  { id: '16:9', label: '16:9 Ngang', sub: 'YouTube' },
  { id: '9:16', label: '9:16 Dọc', sub: 'Shorts / TikTok' },
  { id: '1:1', label: '1:1 Vuông', sub: 'Mạng xã hội' },
]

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
  const [starterId, setStarterId] = useState<InputMode>('script')
  const [title, setTitle] = useState('')
  const [text, setText] = useState('')
  const [kind, setKind] = useState<'OneShot' | 'Series'>('OneShot')
  const [aspectRatio, setAspectRatio] = useState<AspectRatio>('16:9')
  const [visualStylePreset, setVisualStylePreset] = useState<VisualStylePreset>('auto')
  const [narrationMode, setNarrationMode] = useState<NarrationMode>('mixed')
  const [animationMode, setAnimationMode] = useState<AnimationMode>('camera')
  const [targetDurationSec, setTargetDurationSec] = useState<number>(60)
  const [showCustom, setShowCustom] = useState(false)

  const activeStarter =
    STARTER_MODES.find((m) => m.id === starterId) || STARTER_MODES[0]

  const selectStarter = (mode: StarterModeConfig) => {
    setStarterId(mode.id)
    setVisualStylePreset(mode.stylePreset)
    setNarrationMode(mode.narrationMode)
    setAnimationMode(mode.animationMode)
    if (mode.id === 'visual_only' && aspectRatio === '16:9') {
      setTargetDurationSec(25)
    } else if (mode.id === 'educational_brief') {
      setTargetDurationSec(45)
    } else {
      setTargetDurationSec(60)
    }
  }

  const canStart = text.trim().length > 0 && !busy

  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!canStart) return
    onQuickStart({
      title: title.trim(),
      text: text.trim(),
      kind,
      content_type:
        aspectRatio === '9:16' && activeStarter.contentType === 'story' && targetDurationSec <= 60
          ? 'short_social'
          : activeStarter.contentType,
      input_mode: activeStarter.id,
      aspect_ratio: aspectRatio,
      narration_mode: narrationMode,
      animation_mode: animationMode,
      visual_style_preset: visualStylePreset,
      target_duration_sec: targetDurationSec,
    })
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
            <h1>Tạo video theo cách bạn muốn.</h1>
            <p className="cr-lead">
              Kể chuyện, giải thích kiến thức, làm video ngắn 9:16 hay video hình ảnh không lời.
              Mọi công đoạn thích ứng tự động theo loại video — không ép kịch bản hay hoạt hình khi bạn không cần.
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
              Giọng đọc tiếng Việt, căn phụ đề, dựng phim và dự án Kdenlive chạy ngay trên máy tính của bạn.
              Không khóa tính năng xuất phim và không phát sinh chi phí.
            </p>
          </div>

          <form className="cr-starter-form" onSubmit={submit}>
            <div className="cr-intent-pills" role="tablist" aria-label="Cách bắt đầu">
              {STARTER_MODES.map((m) => {
                const Icon = m.icon
                const active = m.id === activeStarter.id
                return (
                  <button
                    key={m.id}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    className={`cr-chip ${active ? 'is-active' : ''}`}
                    onClick={() => selectStarter(m)}
                  >
                    <Icon size={14} />
                    {m.label}
                  </button>
                )
              })}
            </div>

            <div className="cr-field">
              <label htmlFor="cr-idea">{activeStarter.fieldLabel}</label>
              <textarea
                id="cr-idea"
                rows={4}
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder={activeStarter.placeholder}
              />
              <small className="cr-field-hint">{activeStarter.helper}</small>
            </div>

            <div className="cr-format-bar">
              <div className="cr-aspect-pills" role="group" aria-label="Tỷ lệ khung hình">
                {ASPECT_OPTIONS.map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    className={`cr-chip cr-chip-sm ${aspectRatio === opt.id ? 'is-active' : ''}`}
                    onClick={() => setAspectRatio(opt.id)}
                  >
                    <strong>{opt.label}</strong>
                    <span className="cr-chip-sub">{opt.sub}</span>
                  </button>
                ))}
              </div>
              <button
                type="button"
                className="cr-btn cr-btn-ghost cr-btn-sm"
                aria-expanded={showCustom}
                onClick={() => setShowCustom((v) => !v)}
              >
                {showCustom ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
                Tùy chỉnh thêm
              </button>
            </div>

            <div className="cr-starter-row">
              <div className="cr-field cr-field-grow">
                <label htmlFor="cr-title">Tên video (tùy chọn)</label>
                <input
                  id="cr-title"
                  type="text"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Tự đặt theo nội dung nếu để trống"
                />
              </div>
              <div className="cr-field cr-field-compact">
                <label htmlFor="cr-kind">Cấu trúc</label>
                <select
                  id="cr-kind"
                  value={kind}
                  onChange={(e) => setKind(e.target.value as 'OneShot' | 'Series')}
                >
                  <option value="OneShot">Video độc lập</option>
                  <option value="Series">Nhiều tập</option>
                </select>
              </div>
            </div>

            {showCustom && (
              <div className="cr-custom-grid">
                <div className="cr-field">
                  <label htmlFor="cr-style">Phong cách hình ảnh</label>
                  <select
                    id="cr-style"
                    value={visualStylePreset}
                    onChange={(e) =>
                      setVisualStylePreset(e.target.value as VisualStylePreset)
                    }
                  >
                    <option value="auto">Tự động theo chủ đề</option>
                    <option value="cinematic_realistic">Điện ảnh chân thực</option>
                    <option value="illustrated_2d">Minh họa 2D điện ảnh</option>
                    <option value="anime">Anime hiện đại</option>
                    <option value="editorial_infographic">Đồ họa giải thích</option>
                    <option value="minimal_motion">Tối giản hiện đại</option>
                  </select>
                </div>

                <div className="cr-field">
                  <label htmlFor="cr-narration">Lời đọc</label>
                  <select
                    id="cr-narration"
                    value={narrationMode}
                    onChange={(e) =>
                      setNarrationMode(e.target.value as NarrationMode)
                    }
                  >
                    <option value="narrator">Giọng người kể</option>
                    <option value="dialogue">Hội thoại nhân vật</option>
                    <option value="mixed">Kết hợp kể &amp; thoại</option>
                    <option value="none">Không lời</option>
                  </select>
                </div>

                <div className="cr-field">
                  <label htmlFor="cr-anim">Chuyển động</label>
                  <select
                    id="cr-anim"
                    value={animationMode}
                    onChange={(e) =>
                      setAnimationMode(e.target.value as AnimationMode)
                    }
                  >
                    <option value="off">Tĩnh rõ nét</option>
                    <option value="camera">Máy quay nhẹ</option>
                    <option value="character">Hoạt ảnh nhân vật</option>
                  </select>
                </div>

                <div className="cr-field">
                  <label htmlFor="cr-dur">Thời lượng (giây)</label>
                  <input
                    id="cr-dur"
                    type="number"
                    min={10}
                    max={1800}
                    step={5}
                    value={targetDurationSec}
                    onChange={(e) => setTargetDurationSec(Number(e.target.value) || 60)}
                  />
                </div>
              </div>
            )}

            <div className="cr-starter-submit">
              <button
                type="submit"
                className="cr-btn cr-btn-primary cr-btn-lg"
                disabled={!canStart}
              >
                <Sparkles size={16} />
                {busy ? 'Đang chuẩn bị dự án…' : activeStarter.ctaLabel}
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
                  Chọn một kiểu video ở khung phía trên hoặc thử dự án mẫu để bắt đầu ngay.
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
                const thumb =
                  summary?.cover_url ||
                  `/api/recent/thumb?index=${idx}&id=${encodeURIComponent(item.id)}`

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
                        <span>{scenes > 0 ? `${scenes} cảnh` : item.kind === 'Series' ? 'Nhiều tập' : 'Video độc lập'}</span>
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
                              className="cr-btn cr-btn-subtle cr-btn-sm"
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
