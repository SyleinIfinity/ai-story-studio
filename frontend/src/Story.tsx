import { useState } from 'react'
import {
  BookOpenText,
  Split,
  Import,
  Plus,
  UserRound,
  MapPin,
} from 'lucide-react'
import { useDesk } from './context'
import { Field, Modal, JsonEdit } from './ui'
import { api, uid, genres, type Profile, type Line, type Meta } from './types'

export function Story() {
  const d = useDesk(),
    { ch, w, edit, cid } = d,
    [tab, T] = useState('Bản thảo'),
    [mode, M] = useState('story'),
    [seconds, S] = useState(25)
  const tabs = [
    'Bản thảo',
    'Dàn ý',
    'Phân đoạn',
    'Nhân vật',
    'Bối cảnh',
    'Trí nhớ',
    'Cấu hình',
  ]
  const update = (k: 'manuscript' | 'outline', v: string) =>
    edit((w) => {
      w.content.chapters[cid][k] = v
    })
  return (
    <>
      <div className="tabs">
        {tabs.map((t) => (
          <button
            key={t}
            className={tab === t ? 'active' : ''}
            onClick={() => T(t)}
          >
            {t}
          </button>
        ))}
      </div>
      {(tab === 'Bản thảo' || tab === 'Dàn ý') && (
        <div className="editor-pane">
          <div className="toolbar">
            <span>
              <BookOpenText size={16} />
              {w.project.chapters.find((x) => x.id === cid)?.title}
            </span>
            {tab === 'Bản thảo' && (
              <button onClick={() => d.run(() => d.importFile('manuscript'))}>
                <Import />
                Nhập bản thảo
              </button>
            )}
          </div>
          <textarea
            aria-label={tab}
            className="manuscript"
            placeholder={
              tab === 'Bản thảo'
                ? 'Viết những dòng đầu tiên…'
                : 'Lập dàn ý cho câu chuyện…'
            }
            value={tab === 'Bản thảo' ? ch.manuscript : ch.outline}
            onSelect={(e) => {
              const a = e.currentTarget
              d.setSelection(a.value.slice(a.selectionStart, a.selectionEnd))
            }}
            onChange={(e) =>
              update(
                tab === 'Bản thảo' ? 'manuscript' : 'outline',
                e.target.value,
              )
            }
          />
          <div className="editor-foot">
            {
              (tab === 'Bản thảo' ? ch.manuscript : ch.outline)
                .trim()
                .split(/\s+/)
                .filter(Boolean).length
            }{' '}
            từ <span>{w.project.language} · UTF-8</span>
          </div>
        </div>
      )}
      {tab === 'Phân đoạn' && (
        <div className="pad">
          <div className="controls">
            <select
              aria-label="Cách chia"
              value={mode}
              onChange={(e) => M(e.target.value)}
            >
              <option value="story">Theo đoạn văn</option>
              <option value="time">Theo thời lượng</option>
              <option value="hybrid">Kết hợp</option>
            </select>
            {mode !== 'story' && (
              <Field label="Giây / đoạn">
                <input
                  type="number"
                  min={2}
                  max={600}
                  value={seconds}
                  onChange={(e) => S(+e.target.value)}
                />
              </Field>
            )}
            <button
              onClick={() =>
                d.run(async () => {
                  if (
                    !ch.segments.length ||
                    confirm(
                      'Chia lại phân đoạn từ bản thảo? Phiên bản hiện tại sẽ được lưu.',
                    )
                  )
                    await d.command('segment', { mode, seconds })
                })
              }
            >
              <Split />
              Chia bản thảo
            </button>
          </div>
          {ch.segments.map((s) => (
            <details
              key={s.id}
              className="row-detail"
              open={s.id === d.segmentId || undefined}
            >
              <summary onClick={() => d.setSegment(s.id)}>
                {s.stage} · {s.title}
              </summary>
              <Field label="Tên phân đoạn">
                <input
                  value={s.title}
                  onChange={(e) =>
                    edit((w) => {
                      w.content.chapters[cid].segments.find(
                        (x) => x.id === s.id,
                      )!.title = e.target.value
                    })
                  }
                />
              </Field>
              <LineList sid={s.id} />
              <details>
                <summary>Nhịp truyện · {s.beats?.length || 0}</summary>
                {(s.beats || []).map((b) => (
                  <div key={b.id} className="pair">
                    <Field label="Diễn biến">
                      <input
                        value={b.purpose}
                        onChange={(e) =>
                          edit((w) => {
                            w.content.chapters[cid].segments
                              .find((x) => x.id === s.id)!
                              .beats!.find((x) => x.id === b.id)!.purpose =
                              e.target.value
                          })
                        }
                      />
                    </Field>
                    <Field label="Các lời đọc trong nhịp">
                      <select
                        multiple
                        value={b.line_ids}
                        onChange={(e) => {
                          const ids = Array.from(
                            e.currentTarget.selectedOptions,
                            (o) => o.value,
                          )
                          if (ids.length)
                            edit((w) => {
                              w.content.chapters[cid].segments
                                .find((x) => x.id === s.id)!
                                .beats!.find((x) => x.id === b.id)!.line_ids =
                                ids
                            })
                        }}
                      >
                        {s.lines.map((l) => (
                          <option key={l.id} value={l.id}>
                            {l.text.slice(0, 65)}
                          </option>
                        ))}
                      </select>
                    </Field>
                  </div>
                ))}
                <button
                  disabled={!s.lines.length}
                  onClick={() =>
                    edit((w) => {
                      const seg = w.content.chapters[cid].segments.find(
                        (x) => x.id === s.id,
                      )!
                      const line =
                        seg.lines.find(
                          (l) =>
                            !(seg.beats || []).some((b) =>
                              b.line_ids.includes(l.id),
                            ),
                        ) || seg.lines[0]
                      seg.beats ||= []
                      seg.beats.push({
                        id: uid(),
                        purpose: line.text.slice(0, 65),
                        line_ids: [line.id],
                      })
                    })
                  }
                >
                  <Plus /> Thêm nhịp truyện
                </button>
              </details>
              <JsonEdit
                label="Thuộc tính phân đoạn"
                value={s}
                onSave={(v) =>
                  d.run(async () => {
                    const content = structuredClone(w.content)
                    const list = content.chapters[cid].segments
                    list[list.findIndex((x) => x.id === s.id)] = v
                    await api('work/validate', content)
                    edit((w) => {
                      w.content.chapters[cid].segments = list
                    })
                  })
                }
              />
            </details>
          ))}
        </div>
      )}
      {(tab === 'Nhân vật' || tab === 'Bối cảnh') && (
        <Profiles group={tab === 'Nhân vật' ? 'characters' : 'backgrounds'} />
      )}
      {tab === 'Trí nhớ' && (
        <div className="pad">
          {(['bible', 'state'] as const).map((k) => (
            <section key={k}>
              <h3>
                {k === 'bible' ? 'Quy tắc và dữ kiện' : 'Trạng thái hiện tại'}
              </h3>
              {Object.entries(w.content[k].entries).map(([name, value]) => (
                <Field label={traitLabels[name] || name} key={name}>
                  <textarea
                    value={value}
                    onChange={(e) =>
                      edit((w) => {
                        w.content[k].entries[name] = e.target.value
                      })
                    }
                  />
                </Field>
              ))}
              <button
                onClick={() => {
                  const k2 = prompt('Tên ghi chú mới')
                  if (k2)
                    edit((w) => {
                      w.content[k].entries[k2] = ''
                    })
                }}
              >
                <Plus />
                Thêm ghi chú
              </button>
            </section>
          ))}
        </div>
      )}
      {tab === 'Cấu hình' && (
        <div className="pad">
          <Field label="Tên dự án">
            <input
              value={w.project.title}
              onChange={(e) =>
                edit((w) => {
                  w.project.title = e.target.value
                })
              }
            />
          </Field>
          <Field label="Ngôn ngữ đầu ra">
            <input
              value={w.project.language}
              onChange={(e) =>
                edit((w) => {
                  w.project.language = e.target.value
                })
              }
            />
          </Field>
          <Field label="Thể loại chính">
            <input
              list="genres"
              value={w.content.metadata.genre}
              onChange={(e) =>
                edit((w) => {
                  w.content.metadata.genre = e.target.value
                })
              }
            />
            <datalist id="genres">
              {genres.map((g) => (
                <option key={g}>{g}</option>
              ))}
            </datalist>
          </Field>
          <Field label="Thể loại bổ sung">
            <input
              value={w.content.metadata.additional_genres.join(',')}
              onChange={(e) =>
                edit((w) => {
                  w.content.metadata.additional_genres =
                    e.target.value.split(',')
                })
              }
            />
          </Field>
          {Object.entries(metaLabels).map(([key, label]) => (
            <Field label={label} key={key}>
              <input
                value={String(w.content.metadata[key as keyof Meta])}
                type={
                  ['target_minutes', 'estimated_chapters'].includes(key)
                    ? 'number'
                    : 'text'
                }
                onChange={(e) =>
                  edit((w) => {
                    Object.assign(w.content.metadata, {
                      [key]:
                        e.target.type === 'number'
                          ? +e.target.value
                          : e.target.value,
                    })
                  })
                }
              />
            </Field>
          ))}
        </div>
      )}
    </>
  )
}
const metaLabels = {
  idea: 'Ý tưởng',
  perspective: 'Ngôi kể',
  style: 'Văn phong',
  audience: 'Độc giả',
  target_minutes: 'Thời lượng mục tiêu (phút)',
  estimated_chapters: 'Số chương dự kiến',
  tone: 'Sắc thái',
  ending: 'Kiểu kết thúc',
  restrictions: 'Giới hạn nội dung',
  instructions: 'Chỉ dẫn bổ sung',
  visual_style: 'Phong cách hình ảnh',
}
const traitLabels: Record<string, string> = {
  appearance: 'Ngoại hình',
  personality: 'Tính cách',
  voice: 'Giọng nói',
  architecture: 'Kiến trúc',
  lighting: 'Ánh sáng',
  relationships: 'Quan hệ',
  location: 'Địa điểm',
  last_event: 'Sự kiện mới nhất',
  chapter: 'Chương',
}
function Profiles({ group }: { group: 'characters' | 'backgrounds' }) {
  const { w, edit } = useDesk(),
    [profile, P] = useState<Profile | null>(null),
    [extra, E] = useState('')
  return (
    <div className="pad">
      <button
        onClick={() =>
          P({
            id: uid(),
            name: '',
            aliases: [],
            traits: {},
            state: {},
            references: [],
          })
        }
      >
        <Plus />
        {group === 'characters' ? 'Thêm nhân vật' : 'Thêm bối cảnh'}
      </button>
      {w.content[group].map((x) => (
        <button
          className="profile-row"
          key={x.id}
          onClick={() => P(structuredClone(x))}
        >
          {group === 'characters' ? <UserRound /> : <MapPin />}
          <span>
            <strong>{x.name}</strong>
            <small>{Object.values(x.traits).join(' · ')}</small>
          </span>
        </button>
      ))}
      {profile && (
        <Modal
          title={group === 'characters' ? 'Hồ sơ nhân vật' : 'Hồ sơ bối cảnh'}
          close={() => P(null)}
        >
          <Field label="Tên">
            <input
              autoFocus
              value={profile.name}
              onChange={(e) => P({ ...profile, name: e.target.value })}
            />
          </Field>
          <Field label="Tên khác">
            <input
              value={profile.aliases.join(',')}
              onChange={(e) =>
                P({ ...profile, aliases: e.target.value.split(',') })
              }
            />
          </Field>
          {Object.entries(profile.traits).map(([k, v]) => (
            <Field label={traitLabels[k] || k} key={k}>
              <textarea
                value={v}
                onChange={(e) =>
                  P({
                    ...profile,
                    traits: { ...profile.traits, [k]: e.target.value },
                  })
                }
              />
            </Field>
          ))}
          <div className="controls">
            <input
              placeholder="Tên đặc điểm"
              value={extra}
              onChange={(e) => E(e.target.value)}
            />
            <button
              disabled={!extra.trim()}
              onClick={() => {
                P({ ...profile, traits: { ...profile.traits, [extra]: '' } })
                E('')
              }}
            >
              Thêm đặc điểm
            </button>
          </div>
          <Field label="Trạng thái tạm thời">
            <textarea
              value={profile.state.current || ''}
              onChange={(e) =>
                P({
                  ...profile,
                  state: { ...profile.state, current: e.target.value },
                })
              }
            />
          </Field>
          <footer>
            <button
              className="primary"
              disabled={!profile.name.trim()}
              onClick={() => {
                edit((w) => {
                  const a = w.content[group],
                    i = a.findIndex((p) => p.id === profile.id)
                  if (i < 0) a.push(profile)
                  else a[i] = profile
                })
                P(null)
              }}
            >
              Lưu hồ sơ
            </button>
          </footer>
        </Modal>
      )}
    </div>
  )
}
export function LineList({ sid }: { sid: string }) {
  const d = useDesk(),
    s = d.ch.segments.find((s) => s.id === sid)
  if (!s) return null
  const change = (id: string, values: Partial<Line>) =>
    d.edit((w) =>
      Object.assign(
        w.content.chapters[d.cid].segments
          .find((s) => s.id === sid)!
          .lines.find((l) => l.id === id)!,
        values,
      ),
    )
  return (
    <div>
      {s.lines.map((l) => (
        <div className="line-row" key={l.id}>
          <select
            aria-label="Loại lời"
            value={l.kind}
            onChange={(e) =>
              change(l.id, { kind: e.target.value as Line['kind'] })
            }
          >
            <option value="narration">Lời kể</option>
            <option value="dialogue">Lời thoại</option>
          </select>
          <select
            aria-label="Người nói"
            value={l.speaker}
            onChange={(e) => change(l.id, { speaker: e.target.value })}
          >
            <option value="narrator">Người kể</option>
            {d.w.content.characters.map((x) => (
              <option key={x.id} value={x.id}>
                {x.name}
              </option>
            ))}
          </select>
          <textarea
            aria-label="Nội dung lời"
            value={l.text}
            onChange={(e) => change(l.id, { text: e.target.value })}
          />
        </div>
      ))}
      <button
        onClick={() =>
          d.edit((w) =>
            w.content.chapters[d.cid].segments
              .find((s) => s.id === sid)!
              .lines.push({
                id: uid(),
                kind: 'narration',
                speaker: 'narrator',
                text: 'Lời kể mới',
                emotion: '',
                pause_ms: 250,
              }),
          )
        }
      >
        <Plus />
        Thêm lời
      </button>
    </div>
  )
}
