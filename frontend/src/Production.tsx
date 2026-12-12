import { useState } from 'react'
import {
  Image as Picture,
  Plus,
  Import,
  SlidersHorizontal,
  Eye,
  EyeOff,
  Film,
  AudioLines,
  Download,
  Play,
  Layers,
  RotateCw,
} from 'lucide-react'
import { useDesk } from './context'
import { FlowPanel } from './FlowPanel'
import { OutputBundleCard } from './HistoryPanel'
import { Field, Modal, JsonEdit } from './ui'
import { LineList } from './Story'
import {
  categories,
  duration,
  effects,
  api,
  isActiveTake,
  mediaUrl,
  tracks,
  uid,
  type Asset,
  type Clip,
  type Line,
  type Shot,
  type VoiceDirection,
} from './types'

export function AssetPreview({ a }: { a: Asset }) {
  const { w } = useDesk(),
    url = mediaUrl(w, a.id)
  return a.kind === 'image' ? (
    <img className="asset-preview" src={url} alt={a.title} />
  ) : a.kind === 'video' ? (
    <video className="asset-preview" controls src={url} />
  ) : (
    <audio controls src={url} />
  )
}
function preferredSpeech(d: ReturnType<typeof useDesk>) {
  const selected = d.w.content.metadata.speech_provider
  if (selected && selected !== 'auto') return selected
  if (d.home.settings.provider === 'mock') return 'local'
  if (d.w.project.language === 'Tiếng Việt') {
    return d.home.media_policy.vieneu &&
      d.w.content.voices.narrator?.vieneu_voice
      ? 'vieneu'
      : ''
  }
  return d.home.media_policy.free_tts ? 'free-tts' : 'piper'
}

export function Production() {
  const d = useDesk(),
    audio = d.mod === 'audio',
    [tab, T] = useState('work'),
    [gen, G] = useState(false),
    [library, setLibrary] = useState<string[]>([]),
    [entry, setEntry] = useState(''),
    [render, R] = useState(false),
    [chosen, choose] = useState(''),
    [line, L] = useState(''),
    [category, C] = useState(audio ? 'narration' : 'illustrations')
  const assets = d.w.content.assets.filter((a) =>
    audio ? a.kind === 'audio' : a.kind !== 'audio',
  )
  const displayed =
    assets.find((a) => a.id === chosen) ||
    assets
      .filter(
        (a) =>
          !d.segmentId ||
          a.segment_id === d.segmentId ||
          a.category === 'exports' ||
          a.category === 'mixes',
      )
      .at(-1)
  const sub = d.seg || d.ch.segments[0]
  const editShot = (id: string, v: Partial<Shot>) =>
    d.edit((w) =>
      Object.assign(
        w.content.chapters[d.cid].storyboard.find((s) => s.id === id)!,
        v,
      ),
    )
  return (
    <>
      <div className="tabs">
        {[
          ['work', audio ? 'Kịch bản âm thanh' : 'Bảng phân cảnh'],
          ['assets', 'Thư viện tài nguyên'],
          ['options', audio ? 'Giọng đọc' : 'Cấu hình hình ảnh'],
          ['timeline', 'Timeline'],
        ].map(([key, t]) => (
          <button
            key={key}
            className={tab === key ? 'active' : ''}
            onClick={() => T(key)}
          >
            {t}
          </button>
        ))}
      </div>
      <div className="pad production">
        <div className="controls">
          <button
            className="primary"
            onClick={() => G(true)}
            disabled={!d.ch.segments.length}
          >
            {audio ? <AudioLines /> : <Picture />}
            {audio ? 'Tạo lời đọc' : 'Tạo hình ảnh'}
          </button>
          <button
            onClick={() =>
              d.run(async () => {
                if (
                  !d.ch.timeline.clips.length ||
                  confirm(
                    'Dựng lại thời gian từ các lời đọc hiện tại? Phiên bản trước sẽ được lưu.',
                  )
                )
                  await d.command(audio ? 'audio-build' : 'build')
              })
            }
          >
            <Layers />
            {audio ? 'Dựng rãnh âm' : 'Dựng timeline'}
          </button>
          <button
            disabled={!d.ch.timeline.clips.length}
            onClick={() => R(true)}
          >
            <Play />
            {audio ? 'Xuất bản phối' : 'Kết xuất'}
          </button>
        </div>
        {tab === 'work' && (
          <>
            {audio ? (
              <>
                {sub ? (
                  <>
                    <h3>{sub.title}</h3>
                    <LineList sid={sub.id} />
                    <VoiceDirectionPanel sid={sub.id} />
                  </>
                ) : (
                  <p className="muted">
                    Hãy tạo phân đoạn trong Sáng tác truyện.
                  </p>
                )}
                <Field label="Kế hoạch sản xuất âm thanh">
                  <textarea
                    value={d.ch.audio_plan}
                    onChange={(e) =>
                      d.edit((w) => {
                        w.content.chapters[d.cid].audio_plan = e.target.value
                      })
                    }
                  />
                </Field>
              </>
            ) : (
              <>
                <div className="preview-stage">
                  {displayed ? (
                    <AssetPreview a={displayed} />
                  ) : (
                    <div>
                      <Film size={32} />
                      <p>Chưa có hình để xem trước</p>
                    </div>
                  )}
                </div>
                <div className="section-title">
                  <h3>Cảnh quay</h3>
                  <button
                    disabled={!sub}
                    onClick={() =>
                      sub &&
                      d.edit((w) =>
                        w.content.chapters[d.cid].storyboard.push({
                          id: uid(),
                          segment_id: sub.id,
                          description: sub.title,
                          prompt: sub.visual_cues,
                          duration_ms: 5000,
                          effect: 'zoom-in',
                          asset_id: '',
                        }),
                      )
                    }
                  >
                    <Plus />
                    Thêm cảnh
                  </button>
                </div>
                {d.ch.storyboard.map((sh, i) => (
                  <details className="row-detail" key={sh.id}>
                    <summary>
                      Cảnh {i + 1} · {sh.description}
                      {!sh.asset_id
                        ? ' · Thiếu hình'
                        : d.w.outdated.includes(sh.asset_id)
                          ? ' · Cần cập nhật'
                          : ''}
                    </summary>
                    <Field label="Nhịp truyện">
                      <select
                        value={sh.beat_id || ''}
                        onChange={(e) =>
                          editShot(sh.id, {
                            beat_id: e.target.value,
                            line_id: '',
                            offset_ms: null,
                          })
                        }
                      >
                        <option value="">Chọn nhịp truyện</option>
                        {d.ch.segments
                          .find((s) => s.id === sh.segment_id)
                          ?.beats?.map((b) => (
                            <option key={b.id} value={b.id}>
                              {b.purpose}
                            </option>
                          ))}
                      </select>
                    </Field>
                    <Field label="Bắt đầu theo lời đọc">
                      <select
                        value={sh.line_id || ''}
                        onChange={(e) =>
                          editShot(sh.id, {
                            line_id: e.target.value,
                            offset_ms: null,
                          })
                        }
                      >
                        <option value="">Theo nhịp truyện hoặc ước tính</option>
                        {d.ch.segments
                          .find((s) => s.id === sh.segment_id)
                          ?.lines.map((l) => (
                            <option key={l.id} value={l.id}>
                              {l.text.slice(0, 65)}
                            </option>
                          ))}
                      </select>
                    </Field>
                    <div className="pair">
                      <Field label="Mốc thủ công trong phân đoạn (ms)">
                        <input
                          type="number"
                          min="0"
                          placeholder="Tự động"
                          value={sh.offset_ms ?? ''}
                          onChange={(e) =>
                            editShot(sh.id, {
                              offset_ms:
                                e.target.value === ''
                                  ? null
                                  : Number(e.target.value),
                            })
                          }
                        />
                      </Field>
                      <Field label="Vị trí ký tự đầu từ trong lời đọc">
                        <input
                          type="number"
                          min="0"
                          disabled={!sh.line_id && !sh.beat_id}
                          placeholder="Đầu câu"
                          value={sh.word_offset ?? ''}
                          onChange={(e) =>
                            editShot(sh.id, {
                              word_offset:
                                e.target.value === ''
                                  ? null
                                  : Number(e.target.value),
                            })
                          }
                        />
                      </Field>
                    </div>
                    {sh.timing && (
                      <small>
                        Mốc dựng ·{' '}
                        {
                          (
                            {
                              estimated: 'Ước tính',
                              line: 'Theo lời đọc',
                              word: 'Theo từ',
                              manual: 'Thủ công',
                            } as Record<string, string>
                          )[sh.timing]
                        }
                      </small>
                    )}
                    <Field label="Mô tả cảnh">
                      <input
                        value={sh.description}
                        onChange={(e) =>
                          editShot(sh.id, { description: e.target.value })
                        }
                      />
                    </Field>
                    <Field label="Chỉ dẫn tạo ảnh">
                      <textarea
                        value={sh.prompt}
                        onChange={(e) =>
                          editShot(sh.id, { prompt: e.target.value })
                        }
                      />
                    </Field>
                    <Field label="Hình nguồn">
                      <select
                        value={sh.asset_id}
                        onChange={(e) =>
                          editShot(sh.id, { asset_id: e.target.value })
                        }
                      >
                        <option value="">Chưa có hình</option>
                        {assets.map((a) => (
                          <option value={a.id} key={a.id}>
                            {a.title}
                          </option>
                        ))}
                      </select>
                    </Field>
                    <Field label="Phương pháp dựng">
                      <select
                        value={sh.method || 'motion'}
                        onChange={(e) =>
                          editShot(sh.id, { method: e.target.value })
                        }
                      >
                        <option value="static">Ảnh tĩnh</option>
                        <option value="motion">Chuyển động FFmpeg</option>
                        <option value="video">Video chuyển động AI</option>
                      </select>
                    </Field>
                    <Field label="Hiệu ứng">
                      <select
                        value={sh.effect}
                        onChange={(e) =>
                          editShot(sh.id, { effect: e.target.value })
                        }
                      >
                        {Object.entries(effects).map(([k, v]) => (
                          <option key={k} value={k}>
                            {v}
                          </option>
                        ))}
                      </select>
                    </Field>
                    <Field label="Thời lượng tương đối (ms)">
                      <input
                        type="number"
                        min={1}
                        value={sh.duration_ms}
                        onChange={(e) =>
                          editShot(sh.id, { duration_ms: +e.target.value })
                        }
                      />
                    </Field>
                    <details className="row-detail">
                      <summary>
                        Chỉ đạo ống kính &amp; Hoạt hình 2D ·{' '}
                        {sh.mouth_animation_enabled
                          ? `Bật lip-sync (${sh.character_id || sh.active_speaker || 'chưa chọn'})`
                          : 'Tĩnh / Phản ứng'}
                      </summary>
                      <div className="pair">
                        <Field label="Nhân vật nói chính (active_speaker)">
                          <input
                            value={sh.active_speaker || ''}
                            placeholder="vd: narrator, linh, hai"
                            onChange={(e) =>
                              editShot(sh.id, {
                                active_speaker: e.target.value,
                              })
                            }
                          />
                        </Field>
                        <Field label="Ghi chú chủ thể lấy nét (metadata)">
                          <input
                            value={sh.focus_subject || ''}
                            placeholder="vd: nhan_vat_chinh, vat_the_trung_tam"
                            onChange={(e) =>
                              editShot(sh.id, { focus_subject: e.target.value })
                            }
                          />
                        </Field>
                      </div>
                      <Field label="Nhân vật có mặt trong khung (phân cách bằng dấu phẩy)">
                        <input
                          defaultValue={(sh.visible_characters || []).join(', ')}
                          key={sh.id + '-' + (sh.visible_characters || []).join(',')}
                          placeholder="vd: linh, hai"
                          onBlur={(e) =>
                            editShot(sh.id, {
                              visible_characters: e.target.value
                                .split(',')
                                .map((s) => s.trim())
                                .filter(Boolean),
                            })
                          }
                        />
                      </Field>
                      <div className="pair">
                        <Field label="Đón hình trước thoại (anticipation_ms)">
                          <input
                            type="number"
                            min={0}
                            max={10000}
                            step={50}
                            value={sh.anticipation_ms || 0}
                            onChange={(e) =>
                              editShot(sh.id, {
                                anticipation_ms: +e.target.value,
                              })
                            }
                          />
                        </Field>
                        <Field label="Giữ nhịp phản ứng sau thoại (reaction_hold_ms)">
                          <input
                            type="number"
                            min={0}
                            max={10000}
                            step={50}
                            value={sh.reaction_hold_ms || 0}
                            onChange={(e) =>
                              editShot(sh.id, {
                                reaction_hold_ms: +e.target.value,
                              })
                            }
                          />
                        </Field>
                      </div>
                      <label className="check">
                        <input
                          type="checkbox"
                          checked={!!sh.mouth_animation_enabled}
                          onChange={(e) =>
                            editShot(sh.id, {
                              mouth_animation_enabled: e.target.checked,
                            })
                          }
                        />
                        Bật hoạt hình miệng sprite 2D (theo Rhubarb &amp; kiểm soát người nói)
                      </label>
                      {sh.mouth_animation_enabled && (
                        <>
                          <div className="pair">
                            <Field label="Trạng thái miệng gốc khi nghỉ">
                              <select
                                value={sh.resting_mouth_state || 'closed'}
                                onChange={(e) =>
                                  editShot(sh.id, {
                                    resting_mouth_state: e.target
                                      .value as Shot['resting_mouth_state'],
                                  })
                                }
                              >
                                <option value="closed">
                                  Miệng gốc đã khép kín
                                </option>
                                <option value="source_open_needs_plate">
                                  Miệng gốc hơi hé (ghép lớp khép chuẩn)
                                </option>
                              </select>
                            </Field>
                            <Field label="Mã nhân vật sprite">
                              <input
                                value={sh.character_id || sh.active_speaker || ''}
                                onChange={(e) =>
                                  editShot(sh.id, {
                                    character_id: e.target.value,
                                  })
                                }
                              />
                            </Field>
                          </div>
                          <JsonEdit
                            label="Điểm neo miệng (mouth_anchor: x, y, width, height)"
                            value={
                              sh.mouth_anchor || {
                                x: 0.5,
                                y: 0.48,
                                width: 0.048,
                                height: 0.032,
                              }
                            }
                            onSave={(v) => {
                              if (
                                !v ||
                                typeof v !== 'object' ||
                                !Number.isFinite((v as Record<string, number>).x) ||
                                !Number.isFinite((v as Record<string, number>).y)
                              )
                                throw Error()
                              editShot(sh.id, {
                                mouth_anchor: v as Record<string, number>,
                              })
                            }}
                          />
                          <JsonEdit
                            label="Điểm neo mắt (eye_anchor)"
                            value={
                              sh.eye_anchor || {
                                left_x: 0.46,
                                left_y: 0.34,
                                right_x: 0.54,
                                right_y: 0.34,
                                width: 0.03,
                                height: 0.018,
                              }
                            }
                            onSave={(v) => {
                              if (!v || typeof v !== 'object') throw Error()
                              editShot(sh.id, {
                                eye_anchor: v as Record<string, number>,
                              })
                            }}
                          />
                        </>
                      )}
                      {d.ch.timeline.clips.some((cl) => cl.shot_id === sh.id) && (
                        <button
                          onClick={() =>
                            d.run(() =>
                              d.task({
                                kind: 'render',
                                provider: 'local',
                                chapter_ids: [d.cid],
                                shot_id: sh.id,
                                preview: true,
                              }),
                            )
                          }
                        >
                          <Play />
                          Kết xuất xem thử cảnh này (kèm hoạt hình)
                        </button>
                      )}
                    </details>
                  </details>
                ))}
              </>
            )}
          </>
        )}
        {tab === 'assets' && (
          <>
            <div className="controls">
              <select
                aria-label="Loại tài nguyên"
                value={category}
                onChange={(e) => C(e.target.value)}
              >
                {Object.entries(categories)
                  .filter(([k]) =>
                    audio
                      ? [
                          'narration',
                          'dialogue',
                          'ambience',
                          'sound-effects',
                          'music',
                        ].includes(k)
                      : [
                          'characters',
                          'expressions',
                          'backgrounds',
                          'illustrations',
                          'props',
                          'overlays',
                          'effects',
                          'thumbnails',
                        ].includes(k),
                  )
                  .map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
              </select>
              {audio && (
                <select
                  aria-label="Gắn với lời"
                  value={line}
                  onChange={(e) => L(e.target.value)}
                >
                  <option value="">Không gắn với lời</option>
                  {sub?.lines.map((l) => (
                    <option value={l.id} key={l.id}>
                      {l.text.slice(0, 40)}
                    </option>
                  ))}
                </select>
              )}
              <button
                onClick={() =>
                  d.run(() =>
                    d.importFile('media', {
                      category,
                      line_id: line,
                      segment_id: sub?.id || '',
                    }),
                  )
                }
              >
                <Import />
                Nhập tệp
              </button>
            </div>
            <details
              onToggle={(e) => {
                if (e.currentTarget.open)
                  d.run(async () =>
                    setLibrary((await api('work/library')).files),
                  )
              }}
            >
              <summary>Thư viện trên máy</summary>
              <button
                onClick={() =>
                  d.run(async () => {
                    const pick = await api('pick', { kind: 'folder' })
                    if (pick.grant) {
                      setLibrary(
                        (await api('work/library', { grant: pick.grant }))
                          .files,
                      )
                      setEntry('')
                    }
                  })
                }
              >
                Chọn thư mục thư viện
              </button>
              <select
                aria-label="Tệp trong thư viện"
                value={entry}
                onChange={(e) => setEntry(e.target.value)}
              >
                <option value="">Chọn tệp để nhập</option>
                {library
                  .filter((f) =>
                    audio
                      ? /\.(wav|mp3|flac|ogg|aac|m4a)$/i.test(f)
                      : /\.(png|jpg|jpeg|webp|mp4|mov|mkv)$/i.test(f),
                  )
                  .map((f) => (
                    <option key={f}>{f}</option>
                  ))}
              </select>
              <button
                disabled={!entry}
                onClick={() =>
                  d.run(async () => {
                    const w = await d.save()
                    if (!w) return
                    const license = prompt('Nguồn hoặc giấy phép sử dụng', '')
                    if (license === null) return
                    d.setW(
                      await api('work/import/media', {
                        revision: w.revision,
                        chapter_id: d.cid,
                        library_file: entry,
                        category,
                        line_id: line,
                        segment_id: sub?.id || '',
                        license,
                      }),
                    )
                  })
                }
              >
                Nhập từ thư viện
              </button>
            </details>
            <div className="asset-grid">
              {assets.map((a) => (
                <button
                  key={a.id}
                  className={a.id === displayed?.id ? 'chosen' : ''}
                  onClick={() => choose(a.id)}
                >
                  {a.kind === 'image' ? (
                    <img src={mediaUrl(d.w, a.id)} alt="" />
                  ) : a.kind === 'audio' ? (
                    <AudioLines />
                  ) : (
                    <Film />
                  )}
                  <strong>{a.title}</strong>
                  <small>
                    {categories[a.category]} ·{' '}
                    {a.source === 'mock'
                      ? 'Mô phỏng'
                      : a.source === 'flow'
                        ? 'Google Flow'
                        : a.source === 'google'
                          ? 'Google'
                          : a.source === 'local'
                            ? 'Cục bộ'
                            : a.source === 'ffmpeg'
                              ? 'FFmpeg'
                              : 'Nhập tệp'}
                    {d.w.outdated.includes(a.id) ? ' · Cần cập nhật' : ''}
                  </small>
                </button>
              ))}
            </div>
            {displayed && (
              <>
                <h3>{displayed.title}</h3>
                <AssetPreview a={displayed} />
                <div className="controls">
                  <button
                    onClick={() =>
                      d.run(() =>
                        d.importFile('media', {
                          category: displayed.category,
                          replace: displayed.id,
                          line_id: displayed.line_id,
                          segment_id: displayed.segment_id,
                        }),
                      )
                    }
                  >
                    <RotateCw />
                    Thay tệp nguồn
                  </button>
                  <button
                    onClick={() => {
                      const track =
                        (
                          {
                            narration: 'A1',
                            dialogue: 'A2',
                            ambience: 'A3',
                            'sound-effects': 'A4',
                            music: 'A5',
                            overlays: 'V2',
                            effects: 'V3',
                          } as Record<string, string>
                        )[displayed.category] || (audio ? 'A1' : 'V1')
                      d.edit((w) => {
                        const clips = w.content.chapters[d.cid].timeline.clips
                        clips.push(
                          newClip(
                            track,
                            displayed,
                            Math.max(
                              0,
                              ...clips
                                .filter((c) => c.track === track)
                                .map((c) => c.start_ms + c.duration_ms),
                            ),
                          ),
                        )
                      })
                      T('timeline')
                    }}
                  >
                    <Plus />
                    Thêm vào rãnh
                  </button>
                </div>
              </>
            )}
          </>
        )}
        {tab === 'options' &&
          (audio ? (
            <>
              <Field label="Nhịp kể">
                <select
                  value={d.w.content.metadata.pacing || 'balanced'}
                  onChange={(e) =>
                    d.edit((w) => {
                      w.content.metadata.pacing = e.target.value
                    })
                  }
                >
                  <option value="slow">Chậm</option>
                  <option value="balanced">Cân bằng</option>
                  <option value="fast">Nhanh</option>
                </select>
              </Field>
              <Field label="Nguồn giọng đọc ưu tiên">
                <select
                  value={d.w.content.metadata.speech_provider || 'auto'}
                  onChange={(e) =>
                    d.edit((w) => {
                      w.content.metadata.speech_provider = e.target.value
                    })
                  }
                >
                  <option value="auto">Tự chọn theo cấu hình</option>
                  <option value="vieneu">VieNeu v3 Turbo · ngoại tuyến</option>
                  <option value="local">eSpeak NG · chẩn đoán</option>
                  <option value="piper">Piper</option>
                  <option value="free-tts">Gemini TTS miễn phí</option>
                </select>
              </Field>
              {[
                { id: 'narrator', name: 'Người kể chuyện' },
                ...d.w.content.characters,
              ].map((p) => {
                const v = d.w.content.voices[p.id] || {
                  name: 'Kore',
                  style: '',
                  speed: 1,
                }
                const set = (data: object) =>
                  d.edit((w) => {
                    w.content.voices[p.id] = { ...v, ...data }
                  })
                const source = preferredSpeech(d)
                const neural = !source || source === 'vieneu'
                const sample = d.tasks.find(
                  (t) =>
                    t.kind === 'voice-preview' &&
                    t.params.profile_id === p.id &&
                    t.params.provider === (source || 'vieneu') &&
                    t.result?.asset_id,
                )
                return (
                  <section key={p.id}>
                    <h3>{p.name}</h3>
                    <div className="pair">
                      <Field label="Giọng đọc">
                        {neural ? (
                          <select
                            value={v.vieneu_voice || ''}
                            onChange={(e) =>
                              set({ vieneu_voice: e.target.value })
                            }
                          >
                            <option value="">Chọn giọng VieNeu</option>
                            {Object.entries(
                              d.home.media_policy.vieneu_voices || {},
                            ).map(([id, label]) => (
                              <option key={id} value={id}>
                                {label}
                              </option>
                            ))}
                          </select>
                        ) : (
                          <input
                            list="voices"
                            value={v.name}
                            onChange={(e) => set({ name: e.target.value })}
                          />
                        )}
                      </Field>
                      <Field
                        label={
                          neural
                            ? 'Tốc độ phát trên timeline'
                            : 'Tốc độ giọng cục bộ'
                        }
                      >
                        <input
                          type="number"
                          min=".5"
                          max="2"
                          step=".05"
                          value={v.speed}
                          onChange={(e) => set({ speed: +e.target.value })}
                        />
                      </Field>
                    </div>
                    <Field label="Phong cách đọc">
                      <input
                        disabled={neural}
                        placeholder={neural ? 'Theo giọng cài sẵn' : ''}
                        value={v.style}
                        onChange={(e) => set({ style: e.target.value })}
                      />
                    </Field>
                    <button
                      onClick={() =>
                        d.run(() =>
                          d.task({
                            kind: 'voice-preview',
                            provider: source || 'vieneu',
                            profile_id: p.id,
                          }),
                        )
                      }
                    >
                      <Play />
                      {source === 'free-tts'
                        ? 'Nghe thử giọng Gemini miễn phí'
                        : 'Nghe thử giọng cục bộ'}
                    </button>
                    {sample?.result?.asset_id && (
                      <audio
                        controls
                        src={mediaUrl(d.w, sample.result.asset_id)}
                      />
                    )}
                  </section>
                )
              })}
              <datalist id="voices">
                {d.home.media_policy.piper_voices.map((v) => (
                  <option key={v}>{v}</option>
                ))}
                {['Kore', 'Puck', 'Aoede', 'Leda', 'Charon', 'Fenrir'].map(
                  (v) => (
                    <option key={v}>{v}</option>
                  ),
                )}
              </datalist>
            </>
          ) : (
            <>
              <Field label="Nguồn ảnh ưu tiên">
                <select
                  value={d.w.content.metadata.image_provider || 'auto'}
                  onChange={(e) =>
                    d.edit((w) => {
                      w.content.metadata.image_provider = e.target.value
                    })
                  }
                >
                  <option value="auto">Tự chọn theo kết nối</option>
                  <option value="codex">Codex</option>
                  <option value="agy">Antigravity</option>
                  <option value="flow">Google Flow thủ công</option>
                </select>
              </Field>
              <Field label="Yêu cầu chất lượng hình ảnh">
                <input
                  value={d.w.content.metadata.visual_quality || ''}
                  onChange={(e) =>
                    d.edit((w) => {
                      w.content.metadata.visual_quality = e.target.value
                    })
                  }
                />
              </Field>
              <Field label="Hình thức sản xuất">
                <select
                  value={d.w.content.metadata.level}
                  onChange={(e) =>
                    d.edit((w) => {
                      w.content.metadata.level = e.target.value
                    })
                  }
                >
                  <option value="illustrated">Truyện minh họa</option>
                  <option value="motion">Truyện chuyển động</option>
                  <option value="cinematic">Truyện điện ảnh (nhập clip)</option>
                </select>
              </Field>
              <Field label="Phong cách toàn dự án">
                <input
                  list="styles"
                  value={d.w.content.metadata.visual_style}
                  onChange={(e) =>
                    d.edit((w) => {
                      w.content.metadata.visual_style = e.target.value
                    })
                  }
                />
                <datalist id="styles">
                  {[
                    'Anime',
                    'Manhwa',
                    'Manga',
                    'Minh họa Trung Hoa',
                    'Điện ảnh chân thực',
                    'Kinh dị u tối',
                    'Màu nước',
                    'Hoạt hình',
                  ].map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </datalist>
              </Field>
              <Field label="Phong cách riêng của chương">
                <input
                  value={d.ch.style}
                  onChange={(e) =>
                    d.edit((w) => {
                      w.content.chapters[d.cid].style = e.target.value
                    })
                  }
                />
              </Field>
              <h3>Chuẩn hoạt hình 2D thống nhất (Animation Profile)</h3>
              <div className="pair">
                <Field label="Mã phong cách chuẩn (style_id)">
                  <input
                    value={d.w.content.metadata.style_id || ''}
                    placeholder="vd: cinematic-2d-v1"
                    onChange={(e) =>
                      d.edit((w) => {
                        w.content.metadata.style_id = e.target.value
                      })
                    }
                  />
                </Field>
                <Field label="Phương pháp hoạt hình miệng">
                  <select
                    value={
                      d.w.content.metadata.animation_profile?.method ||
                      'sprite_expression'
                    }
                    onChange={(e) =>
                      d.edit((w) => {
                        const ap = w.content.metadata.animation_profile || {
                          version: 'v2.1-sprite-expression',
                          method: 'sprite_expression',
                          forbid_procedural_fallback: true,
                          enable_blink: true,
                          enable_micro_expression: true,
                          enable_camera_shift_breathing: false,
                          mouth_sprite_dir: '',
                          style_id: w.content.metadata.style_id || '',
                        }
                        w.content.metadata.animation_profile = {
                          ...ap,
                          method: e.target.value as
                            | 'sprite_expression'
                            | 'character_sprite'
                            | 'procedural_benchmark_only',
                        }
                      })
                    }
                  >
                    <option value="sprite_expression">
                      Sprite vẽ tay + Biểu cảm cục bộ (Chuẩn V2.1)
                    </option>
                    <option value="character_sprite">
                      Chỉ Sprite miệng vẽ tay theo nhân vật
                    </option>
                  </select>
                </Field>
              </div>
              <Field label="Thư mục gói Sprite nhân vật (mouth_sprite_dir)">
                <input
                  value={
                    d.w.content.metadata.animation_profile?.mouth_sprite_dir ||
                    ''
                  }
                  placeholder="vd: visual/animation/mouth-sprites"
                  onChange={(e) =>
                    d.edit((w) => {
                      const ap = w.content.metadata.animation_profile || {
                        version: 'v2.1-sprite-expression',
                        method: 'sprite_expression',
                        forbid_procedural_fallback: true,
                        enable_blink: true,
                        enable_micro_expression: true,
                        enable_camera_shift_breathing: false,
                        mouth_sprite_dir: '',
                        style_id: w.content.metadata.style_id || '',
                      }
                      w.content.metadata.animation_profile = {
                        ...ap,
                        mouth_sprite_dir: e.target.value,
                      }
                    })
                  }
                />
              </Field>
              <small className="muted">
                Chế độ sản xuất luôn cấm hạ cấp tự động về miệng hình học cơ bản.
              </small>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 8 }}>
                <button
                  onClick={() =>
                    d.run(async () => {
                      const r = await d.command('kdenlive')
                      d.notice(
                        'Đã xuất dự án Kdenlive: ' +
                          r.path +
                          (r.validation?.valid ? ' (Hợp lệ)' : ' (Cần kiểm tra)'),
                      )
                    })
                  }
                >
                  <Download />
                  Xuất dự án Kdenlive (.kdenlive)
                </button>
                <button
                  onClick={() =>
                    d.run(async () => {
                      const r = await d.command('otio')
                      d.notice(r.path + ' · ' + r.warnings.join(' '))
                    })
                  }
                >
                  <Download />
                  Xuất OpenTimelineIO
                </button>
              </div>
              <OutputBundleCard
                bundle={d.w.output_bundle}
                freshness={d.w.freshness}
                chapterId={d.cid}
                onRefresh={() =>
                  d.run(async () => {
                    await d.save()
                    const next = await api('work/read')
                    d.setW(next)
                    d.notice('Đã cập nhật trạng thái bộ 4 sản phẩm đầu ra và độ mới phụ thuộc.')
                  })
                }
              />
            </>
          ))}
        {tab === 'timeline' && <Timeline audio={audio} />}
      </div>
      {gen && <ProduceDialog audio={audio} close={() => G(false)} />}
      {render && (
        <ProduceDialog audio={audio} rendering close={() => R(false)} />
      )}
    </>
  )
}
function emptyDirection(line: Line): VoiceDirection {
  return {
    emotion: line.emotion || '',
    intensity: 0.6,
    narrative_purpose: '',
    delivery: '',
    emphasis: [],
    cue: '',
    cue_isolated: false,
    speaking_rate: 1.0,
    pause_before_ms: 0,
    pause_after_ms: line.pause_ms ?? 250,
    gain_db: 0,
    voice_reference: '',
    phoneme_overrides: {},
    takes: 1,
    selected_take: null,
    temperature: null,
    top_p: null,
    top_k: null,
    repetition_penalty: null,
    timbre: '',
    phrases: [],
  }
}

function VoiceDirectionPanel({ sid }: { sid: string }) {
  const d = useDesk()
  const seg = d.ch.segments.find((s) => s.id === sid)
  if (!seg) return null
  const provider = preferredSpeech(d) || 'vieneu'
  const caps = d.home.media_policy.voice_direction?.[provider]
  const patchDir = (lid: string, patch: Partial<VoiceDirection>) =>
    d.edit((w) => {
      const target = w.content.chapters[d.cid].segments
        .find((s) => s.id === sid)
        ?.lines.find((l) => l.id === lid)
      if (!target) return
      target.direction = { ...(target.direction || emptyDirection(target)), ...patch }
    })

  return (
    <details className="row-detail">
      <summary>
        Chỉ đạo diễn xuất giọng đọc · {seg.lines.filter((l) => l.direction).length}/
        {seg.lines.length} câu đã chỉ đạo ({provider})
      </summary>
      {caps && (
        <div className="muted" style={{ marginBottom: 10 }}>
          <div>
            <strong>Nguồn hiện tại:</strong> {caps.label}
          </div>
          <div>
            <strong>Hỗ trợ thật:</strong> {caps.supported.join(', ')}
          </div>
          {Object.keys(caps.unsupported).length > 0 && (
            <div>
              <strong>Chưa hỗ trợ (không giả lập):</strong>{' '}
              {Object.entries(caps.unsupported)
                .map(([k, v]) => `${k} (${v})`)
                .join(' · ')}
            </div>
          )}
        </div>
      )}
      {seg.lines.map((l) => {
        const dir = l.direction || emptyDirection(l)
        const previewTask = d.tasks.find(
          (t) =>
            t.kind === 'voice-preview' &&
            t.params.line_id === l.id &&
            t.result?.asset_id,
        )
        const existingAudio = d.w.content.assets
          .filter((a) => a.kind === 'audio' && a.line_id === l.id && isActiveTake(a))
          .at(-1)
        return (
          <details className="row-detail" key={l.id}>
            <summary>
              {l.id} · {l.speaker} · {l.text.slice(0, 60)}
              {l.direction ? ' · Có chỉ đạo' : ''}
            </summary>
            <div className="pair">
              <Field label="Nguồn thoại (kiểm soát lip-sync)">
                <select
                  value={l.dialogue_source || ''}
                  onChange={(e) =>
                    d.edit((w) => {
                      const target = w.content.chapters[d.cid].segments
                        .find((s) => s.id === sid)
                        ?.lines.find((x) => x.id === l.id)
                      if (target)
                        target.dialogue_source = e.target
                          .value as Line['dialogue_source']
                    })
                  }
                >
                  <option value="">Tự động theo loại lời đọc</option>
                  <option value="narration">Lời dẫn chuyện (không mở miệng)</option>
                  <option value="on_screen_dialogue">Thoại trực tiếp trong khung</option>
                  <option value="off_screen_dialogue">Thoại ngoài khung hình</option>
                  <option value="supernatural_impersonation">
                    Giả giọng siêu nhiên (chặn lip-sync)
                  </option>
                  <option value="illusory_visual_performance">
                    Ảo ảnh hiện hình (chỉ mở miệng nhân vật giả)
                  </option>
                  <option value="internal_thought">Độc thoại nội tâm</option>
                </select>
              </Field>
              <Field label="Khoảng nghỉ trước dòng trên timeline (ms)">
                <input
                  type="number"
                  min="0"
                  max="15000"
                  step="50"
                  value={l.pause_before_ms || 0}
                  onChange={(e) =>
                    d.edit((w) => {
                      const target = w.content.chapters[d.cid].segments
                        .find((s) => s.id === sid)
                        ?.lines.find((x) => x.id === l.id)
                      if (target) target.pause_before_ms = +e.target.value
                    })
                  }
                />
              </Field>
            </div>
            <div className="pair">
              <Field label="Cảm xúc">
                <input
                  value={dir.emotion}
                  placeholder="vd: nghẹn ngào, hồi hộp, lạnh gáy"
                  onChange={(e) => patchDir(l.id, { emotion: e.target.value })}
                />
              </Field>
              <Field label="Cường độ (0–1)">
                <input
                  type="number"
                  min="0"
                  max="1"
                  step="0.05"
                  value={dir.intensity}
                  onChange={(e) => patchDir(l.id, { intensity: +e.target.value })}
                />
              </Field>
            </div>
            <Field label="Mục đích kể chuyện">
              <input
                value={dir.narrative_purpose}
                placeholder="Vai trò của câu trong nhịp truyện"
                onChange={(e) =>
                  patchDir(l.id, { narrative_purpose: e.target.value })
                }
              />
            </Field>
            <Field label="Chỉ dẫn diễn xuất (tách khỏi lời đọc/phụ đề)">
              <input
                value={dir.delivery}
                placeholder="Không bao giờ được đọc thành tiếng"
                onChange={(e) => patchDir(l.id, { delivery: e.target.value })}
              />
            </Field>
            <div className="pair">
              <Field label="Thẻ phi ngôn từ VieNeu">
                <select
                  value={dir.cue}
                  onChange={(e) =>
                    patchDir(l.id, {
                      cue: e.target.value as VoiceDirection['cue'],
                    })
                  }
                >
                  <option value="">Không dùng</option>
                  <option value="thở dài">[thở dài]</option>
                  <option value="cười">[cười]</option>
                  <option value="hắng giọng">[hắng giọng]</option>
                </select>
              </Field>
              <Field label="Số bản thử (takes)">
                <input
                  type="number"
                  min="1"
                  max="5"
                  value={dir.takes}
                  onChange={(e) => patchDir(l.id, { takes: +e.target.value })}
                />
              </Field>
            </div>
            <div className="pair">
              <Field label="Tốc độ an toàn thanh điệu (0.85–1.15)">
                <input
                  type="number"
                  min="0.8"
                  max="1.25"
                  step="0.02"
                  value={dir.speaking_rate}
                  onChange={(e) =>
                    patchDir(l.id, { speaking_rate: +e.target.value })
                  }
                />
              </Field>
              <Field label="Cân chỉnh âm lượng (dB)">
                <input
                  type="number"
                  min="-6"
                  max="6"
                  step="0.5"
                  value={dir.gain_db}
                  onChange={(e) => patchDir(l.id, { gain_db: +e.target.value })}
                />
              </Field>
            </div>
            <div className="pair">
              <Field label="Nghỉ trước (ms)">
                <input
                  type="number"
                  min="0"
                  max="5000"
                  step="20"
                  value={dir.pause_before_ms}
                  onChange={(e) =>
                    patchDir(l.id, { pause_before_ms: +e.target.value })
                  }
                />
              </Field>
              <Field label="Nghỉ sau mục tiêu (ms)">
                <input
                  type="number"
                  min="0"
                  max="5000"
                  step="20"
                  value={dir.pause_after_ms ?? l.pause_ms}
                  onChange={(e) =>
                    patchDir(l.id, { pause_after_ms: +e.target.value })
                  }
                />
              </Field>
            </div>
            <div className="controls">
              <button
                onClick={() =>
                  d.run(() =>
                    d.task({
                      kind: 'voice-preview',
                      provider,
                      profile_id: l.speaker,
                      line_id: l.id,
                      direction: dir,
                      takes: dir.takes,
                    }),
                  )
                }
              >
                <Play />
                Nghe thử chỉ đạo ({dir.takes} take)
              </button>
              <button
                onClick={() =>
                  d.run(() =>
                    d.task({
                      kind: 'media',
                      provider,
                      media: 'tts',
                      segment_id: sid,
                      line_id: l.id,
                      force: true,
                    }),
                  )
                }
              >
                <RotateCw />
                Tạo lại riêng câu này
              </button>
            </div>
            {existingAudio && (
              <div>
                <small>Bản đang dùng hiện tại:</small>
                <audio controls src={mediaUrl(d.w, existingAudio.id)} />
              </div>
            )}
            {previewTask?.result?.takes?.length ? (
              <div>
                {previewTask.result.takes.map((tk) => (
                  <div key={tk.asset_id}>
                    <small>
                      Bản thử Take {tk.take} ({duration(tk.duration_ms)}):
                    </small>
                    <audio controls src={mediaUrl(d.w, tk.asset_id)} />
                  </div>
                ))}
              </div>
            ) : (
              previewTask?.result?.asset_id && (
                <div>
                  <small>Bản nghe thử mới nhất:</small>
                  <audio
                    controls
                    src={mediaUrl(d.w, previewTask.result.asset_id)}
                  />
                </div>
              )
            )}
          </details>
        )
      })}
    </details>
  )
}

function newClip(track: string, a: Asset, pos: number): Clip {
  return {
    id: uid(),
    track,
    asset_id: a.id,
    segment_id: a.segment_id,
    line_id: a.line_id,
    shot_id: '',
    start_ms: pos,
    duration_ms: a.duration_ms || 5000,
    source_in_ms: 0,
    effect: 'none',
    volume: 1,
    speed: 1,
    fade_in_ms: 0,
    fade_out_ms: 0,
    loop: false,
    enabled: true,
    text: '',
    x: 0,
    y: 0,
    scale: 1,
  }
}
function ProduceDialog({
  audio,
  rendering = false,
  close,
}: {
  audio: boolean
  rendering?: boolean
  close: () => void
}) {
  const d = useDesk(),
    [scope, S] = useState('chapter'),
    [ids, I] = useState([d.cid]),
    [provider, P] = useState(() => {
      const meta = d.w.content.metadata
      if (audio) return preferredSpeech(d)
      return meta.image_provider && meta.image_provider !== 'auto'
        ? meta.image_provider
        : d.home.settings.provider === 'agy' && d.home.agents.agy.ready
          ? 'agy'
          : d.home.agents.codex.ready && d.home.settings.provider !== 'mock'
            ? 'codex'
            : d.home.agents.agy.ready && d.home.settings.provider !== 'mock'
              ? 'agy'
              : 'flow'
    }),
    [shotFilter, filterShots] = useState('needed'),
    [force, F] = useState(false),
    [preview, V] = useState(false),
    [prompt, Q] = useState(''),
    [cat, C] = useState('illustrations'),
    [ref, B] = useState(''),
    [profile, profileChange] = useState(''),
    [line, L] = useState(''),
    [shot, H] = useState('')
  const sub = d.seg || d.ch.segments[0]
  const scopes = rendering
    ? [
        ['chapter', 'Chương hiện tại'],
        ['segment', 'Phân đoạn đã chọn'],
        ...(!audio ? [['shot', 'Một cảnh quay']] : []),
      ]
    : [
        ['chapter', 'Chương hiện tại'],
        ['segment', 'Phân đoạn đã chọn'],
        ['stage', 'Giai đoạn đã chọn'],
        ...(audio ? [['line', 'Một lời đọc']] : [['shot', 'Một cảnh quay']]),
      ]
  if (d.w.project.kind === 'Series')
    scopes.push(['selected', 'Các chương đã chọn'], ['all', 'Toàn bộ truyện'])
  const submit = () =>
    d.run(async () => {
      if (rendering) {
        const q = await d.command('quality')
        if (!audio && scope === 'chapter' && q.blockers?.length)
          throw new Error(q.blockers.join('\n'))
        if (
          q.warnings.length &&
          !confirm(q.warnings.slice(0, 8).join('\n') + '\n\nTiếp tục kết xuất?')
        )
          return
      }
      let forceReplaceExternal = false
      if (
        rendering &&
        !audio &&
        !preview &&
        d.w.output_bundle?.externally_modified_files?.length
      ) {
        if (
          !confirm(
            'Phát hiện chỉnh sửa ngoài ứng dụng trên bộ đầu ra (' +
              d.w.output_bundle.externally_modified_files.join(', ') +
              '). Ứng dụng sẽ lưu checkpoint Git bảo vệ bản cũ trước khi xuất đè. Tiếp tục?',
          )
        )
          return
        forceReplaceExternal = true
      }
      await d.task({
        kind: rendering ? 'render' : 'media',
        provider: rendering ? 'local' : provider,
        media: audio ? 'tts' : 'image',
        force,
        force_replace_external: forceReplaceExternal,
        shot_filter: shotFilter,
        mix: audio && rendering,
        preview,
        category: cat,
        profile_id: profile,
        reference_ids: ref ? [ref] : [],
        prompt,
        chapter_ids:
          scope === 'all'
            ? d.w.project.chapters.map((x) => x.id)
            : scope === 'selected'
              ? ids
              : [d.cid],
        segment_id: ['segment', 'line'].includes(scope) ? sub?.id : '',
        stage: scope === 'stage' ? sub?.stage : '',
        line_id: scope === 'line' ? line || sub?.lines[0]?.id : '',
        shot_id: scope === 'shot' ? shot || d.ch.storyboard[0]?.id : '',
      })
      close()
    })
  return (
    <Modal
      title={
        rendering
          ? audio
            ? 'Xuất bản phối'
            : 'Kết xuất video'
          : audio
            ? 'Tạo lời đọc'
            : 'Tạo tài nguyên hình ảnh'
      }
      close={close}
    >
      <Field label="Phạm vi">
        <select value={scope} onChange={(e) => S(e.target.value)}>
          {scopes
            .filter(
              ([k]) =>
                rendering ||
                provider !== 'flow' ||
                ['chapter', 'segment', 'shot'].includes(k),
            )
            .map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
        </select>
      </Field>
      {scope === 'selected' &&
        d.w.project.chapters.map((c) => (
          <label className="check" key={c.id}>
            <input
              type="checkbox"
              checked={ids.includes(c.id)}
              onChange={(e) =>
                I(
                  e.target.checked
                    ? [...ids, c.id]
                    : ids.filter((i) => i !== c.id),
                )
              }
            />
            {c.title}
          </label>
        ))}
      {scope === 'line' && (
        <Field label="Lời đọc">
          <select
            value={line || sub?.lines[0]?.id}
            onChange={(e) => L(e.target.value)}
          >
            {sub?.lines.map((l) => (
              <option key={l.id} value={l.id}>
                {l.text.slice(0, 70)}
              </option>
            ))}
          </select>
        </Field>
      )}
      {scope === 'shot' && (
        <Field label="Cảnh quay">
          <select
            value={shot || d.ch.storyboard[0]?.id}
            onChange={(e) => H(e.target.value)}
          >
            {d.ch.storyboard.map((s) => (
              <option value={s.id} key={s.id}>
                {s.description}
              </option>
            ))}
          </select>
        </Field>
      )}
      {!rendering && (
        <>
          <Field label="Nhà cung cấp">
            <select
              value={provider}
              onChange={(e) => {
                P(e.target.value)
                S('chapter')
              }}
            >
              {audio && (
                <>
                  <option value="" disabled>
                    Chọn nguồn giọng sau khi nghe thử
                  </option>
                  <option value="vieneu">
                    VieNeu v3 Turbo
                    {d.home.media_policy.vieneu
                      ? ' · ngoại tuyến'
                      : ' · chưa cài'}
                  </option>
                  <option value="local">Giọng đọc cục bộ · eSpeak NG</option>
                </>
              )}
              {audio && (
                <option disabled={!d.home.media_policy.piper} value="piper">
                  Piper · mô hình cục bộ
                </option>
              )}
              {audio && (
                <option
                  disabled={!d.home.media_policy.free_tts}
                  value="free-tts"
                >
                  Gemini TTS · xác minh gói miễn phí
                </option>
              )}
              {!audio && (
                <option value="codex" disabled={!d.home.agents.codex.ready}>
                  Ảnh Codex · hạn mức thuê bao
                </option>
              )}
              {!audio && (
                <option value="agy" disabled={!d.home.agents.agy.ready}>
                  Ảnh Antigravity · hạn mức thuê bao
                </option>
              )}
              {!audio && (
                <option value="flow">Google Flow · chuẩn bị và nhập tệp</option>
              )}
              {d.home.settings.provider === 'mock' && (
                <option value="mock">Mô phỏng kiểm thử</option>
              )}
            </select>
          </Field>
          {!audio && (
            <>
              <Field label="Cảnh cần tạo">
                <select
                  value={shotFilter}
                  onChange={(e) => filterShots(e.target.value)}
                >
                  <option value="needed">Thiếu hình hoặc cần cập nhật</option>
                  <option value="missing">Chỉ cảnh thiếu hình</option>
                  <option value="outdated">Chỉ cảnh cần cập nhật</option>
                </select>
              </Field>
              <Field label="Loại hình ảnh">
                <select
                  value={cat}
                  onChange={(e) => {
                    C(e.target.value)
                    profileChange('')
                  }}
                >
                  {Object.entries(categories)
                    .filter(([k]) =>
                      [
                        'illustrations',
                        'characters',
                        'expressions',
                        'backgrounds',
                        'props',
                        'overlays',
                        'effects',
                        'thumbnails',
                      ].includes(k),
                    )
                    .map(([k, v]) => (
                      <option key={k} value={k}>
                        {v}
                      </option>
                    ))}
                </select>
              </Field>{' '}
              {['characters', 'expressions', 'backgrounds'].includes(cat) && (
                <Field label="Gắn với hồ sơ">
                  <select
                    value={profile}
                    onChange={(e) => profileChange(e.target.value)}
                  >
                    <option value="">Theo phân đoạn</option>
                    {(cat === 'backgrounds'
                      ? d.w.content.backgrounds
                      : d.w.content.characters
                    ).map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </Field>
              )}
              <Field label="Chỉ dẫn tạo ảnh">
                <textarea
                  value={prompt}
                  onChange={(e) => Q(e.target.value)}
                  placeholder="Dùng chỉ dẫn của phân đoạn"
                />
              </Field>
              <Field label="Ảnh tham chiếu">
                <select value={ref} onChange={(e) => B(e.target.value)}>
                  <option value="">Không dùng</option>
                  {d.w.content.assets
                    .filter((a) => a.kind === 'image')
                    .map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.title}
                      </option>
                    ))}
                </select>
              </Field>
            </>
          )}
          <label className="check">
            <input
              type="checkbox"
              checked={force}
              onChange={(e) => F(e.target.checked)}
            />
            Tạo lại cả tài nguyên còn hiệu lực
          </label>
        </>
      )}
      {!rendering && provider === 'flow' && (
        <FlowPanel
          regenerate={force}
          target={{
            segment_id: scope === 'segment' ? sub?.id : '',
            shot_id: scope === 'shot' ? shot || d.ch.storyboard[0]?.id : '',
            profile_id: profile,
            reference_ids: ref ? [ref] : [],
            prompt,
            category: cat,
          }}
        />
      )}
      {rendering && !audio && (
        <>
          <div className="pair">
            {(['width', 'height', 'fps', 'crf'] as const).map((k, i) => (
              <Field
                label={
                  [
                    'Chiều rộng (px)',
                    'Chiều cao (px)',
                    'Khung hình / giây',
                    'Chất lượng (CRF)',
                  ][i]
                }
                key={k}
              >
                <input
                  type="number"
                  value={d.w.content.render[k]}
                  onChange={(e) =>
                    d.edit((w) => {
                      w.content.render[k] = +e.target.value
                    })
                  }
                />
              </Field>
            ))}
          </div>
          <label className="check">
            <input
              type="checkbox"
              checked={preview}
              onChange={(e) => V(e.target.checked)}
            />
            Bản xem thử độ phân giải thấp
          </label>
        </>
      )}
      <footer>
        <button
          className="primary"
          hidden={!rendering && provider === 'flow'}
          onClick={submit}
          disabled={
            (!rendering &&
              (!provider ||
                (provider === 'codex' && !d.home.agents.codex.ready) ||
                (provider === 'agy' && !d.home.agents.agy.ready) ||
                (provider === 'vieneu' && !d.home.media_policy.vieneu) ||
                (provider === 'piper' && !d.home.media_policy.piper) ||
                (provider === 'free-tts' && !d.home.media_policy.free_tts))) ||
            (scope === 'selected' && !ids.length) ||
            (scope === 'shot' && !d.ch.storyboard.length) ||
            (scope === 'line' && !sub?.lines.length)
          }
        >
          {rendering ? 'Bắt đầu kết xuất' : 'Bắt đầu tạo'}
        </button>
      </footer>
    </Modal>
  )
}
export function Timeline({ audio }: { audio: boolean }) {
  const d = useDesk(),
    tl = d.ch.timeline,
    [id, I] = useState(''),
    [scale, Z] = useState(1)
  const clip = tl.clips.find((x) => x.id === id),
    end = Math.max(1000, ...tl.clips.map((x) => x.start_ms + x.duration_ms))
  const set = (values: Partial<Clip>) =>
    d.edit((w) =>
      Object.assign(
        w.content.chapters[d.cid].timeline.clips.find((x) => x.id === id)!,
        values,
      ),
    )
  return (
    <>
      <div className="section-title">
        <h3>Timeline</h3>
        {!audio && (
          <button
            onClick={() => {
              const id = uid()
              d.edit((w) => {
                w.content.chapters[d.cid].timeline.clips.push({
                  id,
                  track: 'V4',
                  asset_id: '',
                  segment_id: d.segmentId,
                  line_id: '',
                  shot_id: '',
                  start_ms: 0,
                  duration_ms: 3000,
                  source_in_ms: 0,
                  effect: 'none',
                  volume: 1,
                  speed: 1,
                  fade_in_ms: 0,
                  fade_out_ms: 0,
                  loop: false,
                  enabled: true,
                  text: 'Tiêu đề mới',
                  x: 0,
                  y: 0,
                  scale: 1,
                  subtitle_position: 'top',
                })
              })
              I(id)
            }}
          >
            <Plus />
            Thêm tiêu đề
          </button>
        )}
        <small>{duration(end)}</small>
        <select
          aria-label="Thu phóng timeline"
          value={scale}
          onChange={(e) => Z(+e.target.value)}
        >
          {[1, 2, 4].map((x) => (
            <option key={x} value={x}>
              {x}×
            </option>
          ))}
        </select>
      </div>
      <div className="timeline">
        <div style={{ minWidth: scale * 100 + '%' }}>
          <div className="ruler">
            <span>0 s</span>
            <span>{(end / 2000).toFixed(1)} s</span>
            <span>{(end / 1000).toFixed(1)} s</span>
          </div>
          {Object.entries(tracks)
            .filter(([k]) => !audio || k.startsWith('A'))
            .map(([track, title]) => (
              <div className="track" key={track}>
                <button
                  title={title}
                  aria-label={'Bật tắt ' + title}
                  onClick={() =>
                    d.edit((w) => {
                      const t = w.content.chapters[d.cid].timeline
                      t.muted = t.muted.includes(track)
                        ? t.muted.filter((x) => x !== track)
                        : [...t.muted, track]
                    })
                  }
                >
                  {tl.muted.includes(track) ? (
                    <EyeOff size={12} />
                  ) : (
                    <Eye size={12} />
                  )}
                  {track}
                </button>
                <div>
                  {tl.clips
                    .filter((c) => c.track === track)
                    .map((c) => (
                      <button
                        title={
                          (d.w.content.assets.find((a) => a.id === c.asset_id)
                            ?.title || c.text) +
                          ' · ' +
                          duration(c.duration_ms)
                        }
                        className={
                          'clip ' +
                          (track[0] === 'A' ? 'audio' : 'visual') +
                          (id === c.id ? ' selected' : '')
                        }
                        key={c.id}
                        style={{
                          left: (c.start_ms / end) * 100 + '%',
                          width: (c.duration_ms / end) * 100 + '%',
                          opacity:
                            !c.enabled || tl.muted.includes(track) ? 0.4 : 1,
                        }}
                        onClick={() => I(c.id)}
                      >
                        {c.text ||
                          d.w.content.assets.find((a) => a.id === c.asset_id)
                            ?.title ||
                          title}
                      </button>
                    ))}
                </div>
              </div>
            ))}
        </div>
      </div>
      <div className="controls">
        {(['normalize', 'duck'] as const).map((k) => (
          <label className="check" key={k}>
            <input
              type="checkbox"
              checked={tl[k]}
              onChange={(e) =>
                d.edit((w) => {
                  w.content.chapters[d.cid].timeline[k] = e.target.checked
                })
              }
            />
            {k === 'duck' ? 'Hạ nhạc khi có lời' : 'Chuẩn hóa âm lượng'}
          </label>
        ))}
        <Field label="Giữ hình kết phim (ending_hold_ms)">
          <input
            type="number"
            min={0}
            max={15000}
            step={100}
            value={tl.ending_hold_ms || 0}
            onChange={(e) =>
              d.edit((w) => {
                w.content.chapters[d.cid].timeline.ending_hold_ms =
                  +e.target.value
              })
            }
          />
        </Field>
      </div>
      {clip && (
        <div className="inspector">
          <h3>
            <SlidersHorizontal size={16} />
            Thuộc tính clip · {clip.track}
          </h3>
          <div className="pair">
            {(
              [
                'start_ms',
                'duration_ms',
                'source_in_ms',
                'volume',
                'speed',
                'fade_in_ms',
                'fade_out_ms',
                'x',
                'y',
                'scale',
              ] as const
            )
              .filter((k) =>
                clip.track === 'V4'
                  ? ['start_ms', 'duration_ms'].includes(k)
                  : clip.track.startsWith('A')
                    ? !['x', 'y', 'scale'].includes(k)
                    : !['volume', 'fade_in_ms', 'fade_out_ms'].includes(k),
              )
              .map((k) => (
                <Field
                  label={
                    {
                      start_ms: 'Vị trí (ms)',
                      duration_ms: 'Thời lượng (ms)',
                      source_in_ms: 'Cắt đầu nguồn (ms)',
                      volume: 'Âm lượng (hệ số)',
                      speed: 'Tốc độ',
                      fade_in_ms: 'Tăng âm (ms)',
                      fade_out_ms: 'Giảm âm (ms)',
                      x: 'Vị trí ngang',
                      y: 'Vị trí dọc',
                      scale: 'Tỷ lệ hình',
                    }[k]
                  }
                  key={k}
                >
                  <input
                    type="number"
                    step="any"
                    value={clip[k]}
                    onChange={(e) =>
                      set({
                        [k]: +e.target.value,
                        ...(['V1', 'A3', 'A4', 'A5'].includes(clip.track) &&
                        ['start_ms', 'duration_ms'].includes(k)
                          ? { manual_timing: true }
                          : {}),
                      })
                    }
                  />
                </Field>
              ))}
          </div>
          {clip.track.startsWith('A') && (
            <div className="pair">
              <Field label="Định vị không gian stereo (-1 trái · +1 phải)">
                <input
                  type="number"
                  min={-1}
                  max={1}
                  step={0.05}
                  value={clip.pan ?? 0}
                  onChange={(e) => set({ pan: +e.target.value })}
                />
              </Field>
              <Field label="Không gian âm học (perspective)">
                <select
                  value={clip.perspective || ''}
                  onChange={(e) => set({ perspective: e.target.value })}
                >
                  <option value="">Mặc định</option>
                  <option value="center">Trung tâm (dẫn chuyện)</option>
                  <option value="room_close">Cận trong buồng gỗ</option>
                  <option value="room_door_left">Cửa gỗ bên trái</option>
                  <option value="room_bed_right">Giường bên phải</option>
                  <option value="outside_distant">Ngoài sân / sau cửa</option>
                  <option value="bolt_resonance">Vọng trong thớ gỗ then</option>
                </select>
              </Field>
            </div>
          )}
          {clip.track === 'V1' && (
            <div className="pair">
              <Field label="J-Cut (âm vào trước hình, ms)">
                <input
                  type="number"
                  min={0}
                  max={5000}
                  step={50}
                  value={clip.j_cut_ms ?? 0}
                  onChange={(e) => set({ j_cut_ms: +e.target.value })}
                />
              </Field>
              <Field label="L-Cut (âm kéo qua cảnh sau, ms)">
                <input
                  type="number"
                  min={0}
                  max={5000}
                  step={50}
                  value={clip.l_cut_ms ?? 0}
                  onChange={(e) => set({ l_cut_ms: +e.target.value })}
                />
              </Field>
            </div>
          )}
          {clip.track === 'V4' ? (
            <>
              <p>
                {clip.caption_source === 'espeak'
                  ? 'Mốc từ bộ tổng hợp eSpeak'
                  : clip.caption_source === 'whisper'
                    ? 'Căn theo giọng đọc'
                    : 'Thời gian ước tính'}
                {clip.caption_uncertain ? ' · Cần kiểm tra' : ''}
              </p>
              {clip.line_id && (
                <button
                  disabled={!d.home.media_policy.whisper}
                  onClick={() =>
                    d.run(() =>
                      d.task({ kind: 'align', line_id: clip.line_id }),
                    )
                  }
                >
                  Căn lại bằng Faster-Whisper
                </button>
              )}
              <Field label="Vị trí phụ đề">
                <select
                  value={clip.subtitle_position || 'bottom'}
                  onChange={(e) =>
                    set({
                      subtitle_position: e.target
                        .value as Clip['subtitle_position'],
                    })
                  }
                >
                  <option value="top">Phía trên</option>
                  <option value="middle">Chính giữa</option>
                  <option value="bottom">Phía dưới</option>
                </select>
              </Field>
              <Field label="Phụ đề">
                <textarea
                  value={clip.text}
                  onChange={(e) => set({ text: e.target.value })}
                />
              </Field>
            </>
          ) : (
            <Field label="Tài nguyên">
              <select
                value={clip.asset_id}
                onChange={(e) => set({ asset_id: e.target.value })}
              >
                {d.w.content.assets
                  .filter((a) =>
                    clip.track.startsWith('A')
                      ? a.kind === 'audio'
                      : a.kind !== 'audio',
                  )
                  .map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.title}
                    </option>
                  ))}
              </select>
            </Field>
          )}
          {clip.track.startsWith('V') && clip.track !== 'V4' && (
            <>
              <Field label="Chuyển cảnh">
                <select
                  value={clip.transition || 'none'}
                  onChange={(e) =>
                    set({ transition: e.target.value as Clip['transition'] })
                  }
                >
                  <option value="none">Cắt trực tiếp</option>
                  <option value="crossfade">Hòa trộn hai cảnh</option>
                </select>
              </Field>
              {clip.transition === 'crossfade' && (
                <Field label="Thời gian hòa trộn (ms)">
                  <input
                    type="number"
                    min={1}
                    max={10000}
                    value={clip.transition_ms || 400}
                    onChange={(e) => set({ transition_ms: +e.target.value })}
                  />
                </Field>
              )}
              <JsonEdit
                label="Mốc chuyển động máy"
                value={clip.keyframes || []}
                onSave={(v) => {
                  if (
                    !Array.isArray(v) ||
                    v.some(
                      (k) =>
                        !k ||
                        !Number.isFinite(k.time_ms) ||
                        !Number.isFinite(k.zoom) ||
                        k.zoom < 1,
                    )
                  )
                    throw Error()
                  set({ keyframes: v })
                }}
              />
              <button
                onClick={() =>
                  set({
                    keyframes: [
                      { time_ms: 0, zoom: 1, x: 0.5, y: 0.5 },
                      { time_ms: clip.duration_ms, zoom: 1.15, x: 0.5, y: 0.5 },
                    ],
                  })
                }
              >
                Tạo hai mốc máy quay
              </button>
            </>
          )}
          {clip.track.startsWith('V') && clip.track !== 'V4' && (
            <Field label="Hiệu ứng">
              <select
                value={clip.effect}
                onChange={(e) => set({ effect: e.target.value })}
              >
                {Object.entries(effects).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
            </Field>
          )}
          <div className="controls">
            <label className="check">
              <input
                type="checkbox"
                checked={clip.enabled}
                onChange={(e) => set({ enabled: e.target.checked })}
              />
              Bật clip
            </label>
            {clip.track !== 'V4' && (
              <label className="check">
                <input
                  type="checkbox"
                  checked={clip.loop}
                  onChange={(e) => set({ loop: e.target.checked })}
                />
                Lặp nguồn
              </label>
            )}
            <button
              onClick={() => {
                if (confirm('Gỡ clip khỏi timeline? Tệp nguồn vẫn được lưu.'))
                  d.edit((w) => {
                    const t = w.content.chapters[d.cid].timeline
                    t.clips = t.clips.filter((x) => x.id !== id)
                  })
              }}
            >
              Gỡ clip
            </button>
          </div>
        </div>
      )}
    </>
  )
}
