import { createPortal } from 'react-dom'
import { useState, useRef, useEffect, type ReactNode } from 'react'
import {
  LayoutDashboard,
  History,
  Cable,
  Settings2,
  ChevronRight,
  PanelLeft,
  FolderOpen,
  Plus,
  Save,
  Folder,
  Monitor,
  CheckCircle2,
  AlertCircle,
  X,
  PanelRightOpen,
  House,
  LoaderCircle,
  Laptop,
  FileText,
} from 'lucide-react'
import {
  api,
  friendlyError,
  names,
  setPath,
  stamp,
  type Home,
  type Workspace,
  type Studio,
  type Task,
} from './types'
import { Welcome, CreateForm, Modal, studioIcons } from './ui'
import { Story } from './Story'
import { Production } from './Production'
import { Assistant, Jobs } from './Assistant'
import { HistoryPanel } from './HistoryPanel'
import { SettingsPanel } from './Settings'
import { Context, type Desk } from './context'
import { CreatorHome, type QuickStartOptions } from './creator/CreatorHome'
import { MovieWorkspace } from './creator/MovieWorkspace'

export default function App() {
  const [home, H] = useState<Home | null>(null),
    [w, W] = useState<Workspace | null>(null),
    [mod, M] = useState<Studio>('story'),
    [cid, C] = useState(''),
    [segmentId, S] = useState(''),
    [selection, Q] = useState('')
  const [modal, D] = useState(''),
    [pick, F] = useState({ grant: '', path: '', template: '' }),
    [menu, U] = useState(''),
    [tasks, T] = useState<Task[]>([]),
    [versions, V] = useState<{ id: string; time: string; files: string[] }[]>(
      [],
    )
  const [repairKey, repairGrant] = useState('')
  const [busy, B] = useState(0),
    [toast, N] = useState(''),
    [error, E] = useState(false),
    [changed, Y] = useState(false),
    [dirty, A] = useState(false),
    [sidebar, L] = useState(true),
    [assist, G] = useState(true),
    [requested, R] = useState<Studio>('story')
  const [panelWidth, panelSize] = useState(
    () => Number(localStorage.getItem('assistantWidth')) || 260,
  )
  const [uiMode, setUiMode] = useState<'creator' | 'expert'>(() => {
    const q = new URLSearchParams(location.search).get('mode')
    if (q === 'expert' || q === 'creator') {
      localStorage.setItem('studioUiMode', q)
      return q
    }
    return localStorage.getItem('studioUiMode') === 'expert' ? 'expert' : 'creator'
  })
  const [autoplayExport, setAutoplayExport] = useState(false)
  const switchMode = (nextMode: 'creator' | 'expert', preferredStudio?: Studio) => {
    setUiMode(nextMode)
    localStorage.setItem('studioUiMode', nextMode)
    if (preferredStudio) M(preferredStudio)
  }
  useEffect(() => {
    document.body.classList.toggle('cr-mode-active', uiMode === 'creator')
    return () => document.body.classList.remove('cr-mode-active')
  }, [uiMode])
  const resizePanel = (px: number) => {
    const size = Math.max(200, Math.min(470, Math.round(px)))
    panelSize(size)
    localStorage.setItem('assistantWidth', String(size))
  }
  const draft = useRef<Workspace | null>(null),
    unsaved = useRef(false),
    inflight = useRef<Promise<Workspace | null> | null>(null),
    live = useRef(false),
    importing = useRef(false)
  const notify = (msg: string, bad = false) => {
    N(msg)
    E(bad)
  }
  const setW = (next: Workspace) => {
    draft.current = next
    W(next)
    setPath(next.path)
    unsaved.current = false
    A(false)
    Y(false)
  }
  const enter = (next: Workspace, preferred?: Studio) => {
    setW(next)
    C(
      next.project.chapters.some((c) => c.id === next.state.chapter_id)
        ? next.state.chapter_id!
        : next.project.chapters[0].id,
    )
    M(preferred || next.state.module || 'story')
    S(next.state.segment_id || '')
    T([])
    Q('')
    D('')
  }
  const refresh = async () => {
    const h = await api<Home>('home')
    H(h)
  }
  const run = (fn: () => Promise<unknown>) => {
    B((n) => n + 1)
    void fn()
      .catch((e) => notify(friendlyError(e).message, true))
      .finally(() => B((n) => n - 1))
  }
  const quickStartMovie = async (opts: QuickStartOptions) => {
    const picked = await api<{ grant?: string; path?: string }>('pick', {
      kind: 'folder',
    })
    if (!picked.grant) return
    const next = await api<Workspace>('work/project/quick-draft', {
      grant: picked.grant,
      title: opts.title || undefined,
      idea: opts.input_mode === 'idea' ? opts.text : undefined,
      manuscript: opts.input_mode !== 'idea' ? opts.text : undefined,
      text: opts.text,
      kind: opts.kind,
      content_type: opts.content_type,
      input_mode: opts.input_mode,
      aspect_ratio: opts.aspect_ratio,
      narration_mode: opts.narration_mode,
      animation_mode: opts.animation_mode,
      visual_style_preset: opts.visual_style_preset,
      target_duration_sec: opts.target_duration_sec,
      subfolder: true,
    })
    enter(next, 'story')
    await refresh()
    notify(
      opts.input_mode === 'idea'
        ? 'Đã lưu ý tưởng phim. Bạn có thể nhờ AI phát triển kịch bản ngay.'
        : 'Đã tạo dự án và chia cảnh sẵn sàng.',
    )
  }
  useEffect(() => {
    let closed = false
    ;(async () => {
      const hash = new URLSearchParams(location.hash.slice(1)),
        key = hash.get('launch')
      if (key) {
        const auth = await api('connect', { key })
        sessionStorage.setItem('studioWindow', auth.window_key)
        history.replaceState(null, '', location.pathname + location.search)
      }
      const h = await api<Home>('home')
      if (!closed) {
        H(h)
        if (h.open) enter(h.open)
      }
    })().catch((e) => notify(e.message, true))
    return () => {
      closed = true
    }
  }, [])
  useEffect(() => {
    if (toast && !error) {
      const t = setTimeout(() => N(''), 4800)
      return () => clearTimeout(t)
    }
  }, [toast, error])
  const edit = (fn: (copy: Workspace) => void) => {
    if (!draft.current) return
    const copy = structuredClone(draft.current)
    fn(copy)
    draft.current = copy
    W(copy)
    unsaved.current = true
    A(true)
  }
  const save = async (): Promise<Workspace | null> => {
    if (inflight.current) {
      await inflight.current
      return unsaved.current ? save() : draft.current
    }
    const old = draft.current
    if (!old || !unsaved.current) return old
    if (changed)
      throw Error(
        'Tệp trên đĩa đã thay đổi. Hãy sao chép nội dung đang sửa và tải lại dự án.',
      )
    const commit = (async () => {
      const next = await api<Workspace>('work/save', {
        revision: old.revision,
        project: old.project,
        content: old.content,
      })
      if (draft.current === old) setW(next)
      else if (draft.current?.path === old.path) {
        const merged = { ...draft.current, revision: next.revision }
        draft.current = merged
        W(merged)
      }
      return draft.current
    })()
    inflight.current = commit
    try {
      return await commit
    } finally {
      inflight.current = null
    }
  }
  useEffect(() => {
    if (!dirty || changed || !home?.settings.autosave) return
    const t = setTimeout(() => run(save), 1100)
    return () => clearTimeout(t)
  }, [w, dirty, home?.settings.autosave, changed])
  useEffect(() => {
    const f = (e: BeforeUnloadEvent) => {
      if (unsaved.current) {
        e.preventDefault()
        e.returnValue = ''
      }
    }
    window.addEventListener('beforeunload', f)
    return () => window.removeEventListener('beforeunload', f)
  }, [])
  useEffect(() => {
    if (!w || !cid) return
    const t = setTimeout(
      () =>
        api('work/view', {
          module: mod,
          chapter_id: cid,
          segment_id: segmentId,
        }).catch(() => {}),
      200,
    )
    return () => clearTimeout(t)
  }, [mod, cid, segmentId, w?.path])
  useEffect(() => {
    if (!w) return
    let closed = false,
      timer: ReturnType<typeof setTimeout>
    const original = w.path
    const tick = async () => {
      try {
        const rows = await api<Task[]>('work/tasks')
        if (closed || draft.current?.path !== original) return
        T(rows)
        const running = rows.some((x) =>
          ['running', 'pending'].includes(x.status),
        )
        const was = live.current
        live.current = running
        if (
          was &&
          !running &&
          rows.some(
            (t) =>
              t.kind === 'agent' && ['failed', 'waiting'].includes(t.status),
          )
        )
          await refresh()
        if (!inflight.current && !importing.current) {
          const before = draft.current
          const r = await api<{ revision: string }>('work/revision')
          if (closed || draft.current?.path !== original) return
          if (r.revision !== before?.revision) {
            if (unsaved.current) Y(true)
            else {
              const next = await api<Workspace>('work/read')
              if (
                !closed &&
                !unsaved.current &&
                !inflight.current &&
                draft.current === before
              )
                setW(next)
            }
          } else if (was && !running && !unsaved.current) {
            const next = await api<Workspace>('work/read')
            if (!closed && !unsaved.current && draft.current === before)
              setW(next)
          }
        }
      } catch (e) {
        if (!closed) notify((e as Error).message, true)
      } finally {
        if (!closed) timer = setTimeout(tick, live.current ? 650 : 2400)
      }
    }
    tick()
    return () => {
      closed = true
      clearTimeout(timer)
    }
  }, [w?.path])
  const folder = async () =>
    api<{ path?: string; grant?: string }>('pick', { kind: 'folder' })
  const create = async (template = '', studio: Studio = 'story') => {
    await save()
    const f = await folder()
    if (f.grant) {
      F({ grant: f.grant, path: f.path!, template })
      R(studio)
      D('create')
    }
  }
  const open = async (path = '', studio?: Studio) => {
    await save()
    const f = path ? { recent: path } : await folder()
    if (!path && !('grant' in f)) return
    try {
      enter(
        await api('open', path ? f : { grant: (f as { grant: string }).grant }),
        studio,
      )
      await refresh()
    } catch (e) {
      const problem = (
        e as { details?: { repair?: string; versions?: typeof versions } }
      ).details
      if (!problem?.repair || !problem.versions) throw e
      repairGrant(problem.repair)
      V(problem.versions)
      D('repair')
    }
  }
  const openStudio = (m: Studio) => {
    if (w) {
      M(m)
      Q('')
    } else {
      R(m)
      D('choose')
    }
  }
  const reload = async () => {
    if (unsaved.current && !confirm('Tải lại và bỏ các sửa đổi chưa lưu?'))
      return
    const next = await api<Workspace>('work/read')
    setW(next)
    if (!next.project.chapters.some((x) => x.id === cid))
      C(next.project.chapters[0].id)
    notify('Đã tải lại dự án.')
  }
  const close = async () => {
    await save()
    await api('work/close', {})
    W(null)
    draft.current = null
    setPath('')
    C('')
    D('')
    T([])
    await refresh()
  }
  const duplicate = async (action: 'duplicate' | 'export') => {
    await save()
    const f = await folder()
    if (!f.grant) return
    const r = await api('work/copy/' + action, { grant: f.grant })
    if (action === 'duplicate') enter(r)
    else notify('Đã xuất dự án: ' + r.path)
    await refresh()
  }
  const command = async (action: string, more: object = {}) => {
    const saved = await save()
    if (!saved) return
    const current = await api<Workspace>('work/read')
    if (current.path !== saved.path || unsaved.current)
      throw Error('Dự án vừa thay đổi. Hãy lưu rồi thử lại.')
    if (current.revision !== saved.revision) setW(current)
    const r = await api('work/chapter/' + action, {
      chapter_id: cid,
      revision: current.revision,
      ...more,
    })
    if (r.project) {
      setW(r)
      if (action === 'add') {
        C(r.project.chapters.at(-1).id)
        S('')
      }
    }
    return r
  }
  const task = async (data: Record<string, unknown>) => {
    await save()
    const started = await api<{ id: string }>('work/task', { chapter_id: cid, ...data })
    live.current = true
    T(await api('work/tasks'))
    notify('Đã bắt đầu tác vụ.')
    return started
  }
  const importFile = async (
    kind: 'media' | 'manuscript',
    opts: object = {},
  ) => {
    const c = await save()
    if (!c) return
    const f = await api('pick', { kind })
    if (!f.grant) return
    const license =
      kind === 'media'
        ? prompt('Nguồn hoặc giấy phép sử dụng', 'Tài nguyên được phép sử dụng')
        : ''
    if (license === null) return
    if (
      kind === 'manuscript' &&
      c.content.chapters[cid].manuscript &&
      !confirm(
        'Thay bản thảo hiện tại bằng tệp đã chọn? Phiên bản cũ sẽ được lưu.',
      )
    )
      return
    importing.current = true
    try {
      setW(
        await api('work/import/' + kind, {
          grant: f.grant,
          chapter_id: cid,
          revision: c.revision,
          license,
          ...opts,
        }),
      )
      notify('Đã nhập tệp.')
    } finally {
      importing.current = false
    }
  }
  const recovery = async () => {
    await save()
    V(await api('work/versions'))
    D('versions')
  }
  const quality = async () => {
    const r = await command('quality')
    notify(
      r.warnings.length
        ? r.warnings.join('\n')
        : 'Các kiểm tra tự động đã hoàn tất, chưa phát hiện lỗi.',
    )
  }
  const menuAction = (fn: () => unknown) => {
    U('')
    fn()
  }
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (
        (e.ctrlKey || e.metaKey) &&
        ['s', 'o'].includes(e.key.toLowerCase())
      ) {
        e.preventDefault()
        if (e.key.toLowerCase() === 's')
          run(async () => {
            if (await save()) notify('Đã lưu toàn bộ dự án.')
          })
        else run(() => open())
      }
      if (e.key === 'Escape') U('')
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  })
  const nav = (
    icon: ReactNode,
    text: string,
    fn: () => void,
    active = false,
  ) => (
    <button
      className={'nav ' + (active ? 'active' : '')}
      aria-label={text}
      title={text}
      onClick={fn}
    >
      {icon}
      <span>{text}</span>
    </button>
  )
  const ch = w?.content.chapters[cid]
  const desk: Desk | null =
    w && ch && home
      ? {
          w,
          home,
          mod,
          cid,
          ch,
          seg: ch.segments.find((s) => s.id === segmentId),
          segmentId,
          setSegment: S,
          edit,
          run,
          save,
          setW,
          notice: notify,
          dialog: D,
          tasks,
          task,
          command,
          importFile,
          selection,
          setSelection: Q,
        }
      : null
  const entries: Record<string, [string, () => void, boolean?][]> = {
    Tệp: [
      ['Tạo dự án mới', () => run(() => create())],
      ['Mở dự án', () => run(() => open())],
      ['Lưu  ·  Ctrl+S', () => run(save), !w],
      ['Lưu tất cả  ·  Ctrl+Shift+S', () => run(save), !w],
      ['Xuất dự án ZIP', () => run(() => duplicate('export')), !w],
      ['Đóng dự án', () => run(close), !w],
    ],
    'Chỉnh sửa': [
      ['Lịch sử dự án (Git)', () => D('git-history'), !w],
      ['Khôi phục bản sao lưu nhanh', () => run(recovery), !w],
      ['Tự động lưu', () => D('settings')],
    ],
    'Không gian làm việc': [
      ['Dự án gần đây', () => D('recent')],
      ['Tải lại dự án', () => run(reload), !w],
      ['Nhân bản dự án', () => run(() => duplicate('duplicate')), !w],
      [
        'Mở trong trình quản lý tệp',
        () => run(() => api('work/reveal', {})),
        !w,
      ],
      ['Kiểm tra dự án', () => run(quality), !w],
    ],
    Agent: [['Kết nối AI Agent', () => D('agents')]],
    'Cài đặt': [['Cài đặt ứng dụng', () => D('settings')]],
  }
  const sharedOverlays = (
    <>
      {toast &&
        createPortal(
          <div
            className={'toast ' + (error ? 'error' : '')}
            role={error ? 'alert' : 'status'}
          >
            {error ? <AlertCircle /> : <CheckCircle2 />}
            <span>{toast}</span>
            <button
              className="icon"
              onClick={() => N('')}
              aria-label="Đóng thông báo"
            >
              <X size={15} />
            </button>
          </div>,
          document.querySelector('dialog[open]') || document.body,
        )}
      {modal === 'create' && (
        <Modal
          title={pick.template ? 'Tạo dự án từ mẫu' : 'Tạo dự án mới'}
          close={() => D('')}
        >
          <CreateForm
            path={pick.path}
            template={pick.template}
            submit={(data) =>
              run(async () => {
                enter(
                  await api('create', { ...data, grant: pick.grant }),
                  requested,
                )
                await refresh()
                notify('Đã tạo dự án.')
              })
            }
          />
        </Modal>
      )}
      {modal === 'choose' && (
        <Modal title={names[requested]} close={() => D('')}>
          <p>Chọn dự án để mở studio.</p>
          <div className="controls">
            <button
              className="primary"
              onClick={() => run(() => create('', requested))}
            >
              <Plus />
              Tạo dự án mới
            </button>
            <button onClick={() => run(() => open('', requested))}>
              <FolderOpen />
              Mở dự án
            </button>
          </div>
        </Modal>
      )}
      {modal === 'recent' && (
        <Modal title="Dự án gần đây" close={() => D('')}>
          {home?.recent.length ? (
            home.recent.map((r) => (
              <button
                className="profile-row"
                key={r.path}
                onClick={() => run(() => open(r.path))}
              >
                <Folder />
                <span>
                  <strong>{r.title}</strong>
                  <small>
                    {r.kind} · {stamp(r.opened)}
                  </small>
                  <small>{r.path}</small>
                </span>
              </button>
            ))
          ) : (
            <p>Chưa có dự án gần đây.</p>
          )}
          <footer>
            <button onClick={() => run(() => open())}>
              <FolderOpen />
              Mở dự án
            </button>
          </footer>
        </Modal>
      )}
      {(modal === 'agents' || modal === 'settings') && (
        <Modal
          title={modal === 'agents' ? 'Kết nối AI Agent' : 'Cài đặt'}
          close={() => D('')}
        >
          {home ? (
            <SettingsPanel
              home={{ ...home, open: w }}
              agents={modal === 'agents'}
              refresh={refresh}
              run={run}
              notice={notify}
            />
          ) : (
            <p>Hãy khởi chạy ứng dụng bằng launch.sh hoặc launch.bat.</p>
          )}
        </Modal>
      )}
      {modal === 'git-history' && w && (
        <Modal title="Lịch sử dự án (Git cục bộ)" close={() => D('')}>
          <HistoryPanel
            run={run}
            notify={notify}
            flushSave={save}
            onWorkspaceReload={(ws) => enter(ws, mod)}
            home={home}
            workspace={w}
          />
        </Modal>
      )}
      {(modal === 'versions' || modal === 'repair') && (
        <Modal
          title={
            modal === 'repair' ? 'Phục hồi dự án bị lỗi' : 'Khôi phục phiên bản'
          }
          close={() => D('')}
        >
          {!versions.length && <p>Chưa có phiên bản trước.</p>}
          {versions.map((v) => (
            <button
              className="profile-row"
              key={v.id}
              onClick={() =>
                run(async () => {
                  if (confirm('Khôi phục dữ liệu của phiên bản đã chọn?')) {
                    enter(
                      modal === 'repair'
                        ? await api('repair', {
                            grant: repairKey,
                            version: v.id,
                          })
                        : await api('work/restore/' + v.id, {
                            revision: draft.current?.revision,
                          }),
                    )
                    await refresh()
                    notify('Đã khôi phục phiên bản.')
                  }
                })
              }
            >
              <History />
              <span>
                <strong>{stamp(v.time)}</strong>
                <small>{v.files.join(', ')}</small>
              </span>
            </button>
          ))}
        </Modal>
      )}
    </>
  )
  if (uiMode === 'creator') {
    return (
      <>
        {w && home ? (
          <MovieWorkspace
            home={home}
            workspace={w}
            chapterId={cid}
            segmentId={segmentId}
            tasks={tasks}
            autoplayExport={autoplayExport}
            onConsumeAutoplay={() => setAutoplayExport(false)}
            onChangeChapter={(nextCid) => {
              C(nextCid)
              S('')
            }}
            onChangeSegment={S}
            onBackHome={() => run(close)}
            onWorkspaceUpdated={setW}
            onSaveWorkspace={save}
            onEditWorkspace={edit}
            onStartTask={task}
            onOpenSettings={() => D('settings')}
            onOpenAgentSettings={() => D('agents')}
            onSwitchExpert={(preferred) => switchMode('expert', preferred)}
            onNotice={notify}
          />
        ) : home ? (
          <CreatorHome
            home={home}
            busy={busy > 0}
            onQuickStart={(opts) => run(() => quickStartMovie(opts))}
            onOpenFolder={() => run(() => open())}
            onOpenRecent={(path, auto) => {
              setAutoplayExport(Boolean(auto))
              run(() => open(path))
            }}
            onStartSample={() => run(() => create('OneShot'))}
            onOpenSettings={() => D('settings')}
            onSwitchExpert={() => switchMode('expert')}
          />
        ) : (
          <div className="cr-boot">
            <LoaderCircle size={22} className="spin" />
            <span>Đang khởi động AI Story Studio…</span>
          </div>
        )}
        {sharedOverlays}
      </>
    )
  }
  return (
    <div
      className={
        'app ' + (!sidebar ? 'collapsed ' : '') + (w ? 'project-mode' : '')
      }
    >
      <aside className="sidebar">
        <div className="brand">
          <img src="/studio.svg" alt="" />
          <strong>
            AI Story <b>Studio</b>
          </strong>
        </div>
        <div className="side-nav">
          <div className="nav-label">Không gian làm việc</div>
          {nav(
            <LayoutDashboard />,
            w ? 'Dự án hiện tại' : 'Tổng quan',
            () =>
              w
                ? M('story')
                : document
                    .querySelector('.main-scroll')
                    ?.scrollTo({ top: 0, behavior: 'smooth' }),
            !w,
          )}
          {nav(<History />, 'Dự án gần đây', () => D('recent'))}
          {w && nav(<History />, 'Lịch sử dự án (Git)', () => D('git-history'))}
          <div className="nav-label">Sản xuất</div>
          {(Object.keys(names) as Studio[]).map((k) => {
            const Icon = studioIcons[k]
            return (
              <div key={k}>
                {nav(
                  <Icon className={'ink ' + k} />,
                  names[k],
                  () => openStudio(k),
                  !!w && mod === k,
                )}
              </div>
            )
          })}
          {w && (
            <>
              <div className="nav-label">Cây dự án</div>
              <div className="tree">
                <div>
                  <Folder size={14} />
                  <strong>{w.project.title}</strong>
                </div>
                {w.project.chapters.map((ref) => (
                  <div key={ref.id} className="tree-chapter">
                    <button
                      className={ref.id === cid ? 'sel' : ''}
                      onClick={() => {
                        C(ref.id)
                        S('')
                        Q('')
                      }}
                    >
                      <FileText size={13} />
                      {ref.title}
                    </button>
                    {ref.id === cid &&
                      ch?.segments.map((s) => (
                        <button
                          key={s.id}
                          className={
                            'tree-segment ' + (s.id === segmentId ? 'sel' : '')
                          }
                          onClick={() => S(s.id)}
                        >
                          {s.title}
                        </button>
                      ))}
                  </div>
                ))}
                {w.project.kind === 'Series' && (
                  <button
                    onClick={() => {
                      const title = prompt(
                        'Tên chương mới',
                        'Chương ' + (w.project.chapters.length + 1),
                      )
                      if (title) run(() => command('add', { title }))
                    }}
                  >
                    <Plus size={14} />
                    Thêm chương
                  </button>
                )}
              </div>
            </>
          )}
          <div className="utilities">
            <div className="nav-label">Công cụ</div>
            {nav(<Cable />, 'Kết nối AI Agent', () => D('agents'))}
            {nav(<Settings2 />, 'Cài đặt', () => D('settings'))}
          </div>
        </div>
        <div className="local">
          <span className="local-icon">
            <Laptop size={17} />
          </span>
          <div>
            <strong>Máy cục bộ</strong>
            <small>
              <i className={'dot ' + (home ? 'ok' : '')} />
              {home ? 'Đang hoạt động' : 'Chưa kết nối'}
            </small>
          </div>
        </div>
      </aside>
      <div className="shell">
        <div className="menubar">
          <button
            className="icon"
            aria-label="Ẩn hiện thanh bên"
            onClick={() => L(!sidebar)}
          >
            <PanelLeft size={16} />
          </button>
          {Object.entries(entries).map(([key, items]) => (
            <div className="menu" key={key}>
              <button
                className={menu === key ? 'sel' : ''}
                onClick={() => U(menu === key ? '' : key)}
              >
                {key}
              </button>
              {menu === key && (
                <div className="dropdown">
                  {items.map(([t, f, off]) => (
                    <button
                      key={t}
                      disabled={off}
                      onClick={() => menuAction(f)}
                    >
                      {t}
                    </button>
                  ))}
                </div>
              )}
            </div>
          ))}
          {menu && <div className="menu-backdrop" onClick={() => U('')} />}
        </div>
        <header className="breadcrumb">
          <span>
            <House size={15} /> <ChevronRight size={13} />{' '}
            {w ? w.project.title : 'Không gian làm việc'}{' '}
            <ChevronRight size={13} />{' '}
            <strong>{w ? names[mod] : 'Tổng quan'}</strong>
          </span>
          <div className="top-right">
            <button
              className="cr-return-pill"
              onClick={() => switchMode('creator')}
              title="Quay lại giao diện Xưởng phim gọn nhẹ"
            >
              Quay lại Xưởng phim
            </button>
            {busy > 0 && <LoaderCircle size={15} className="spin" />}
            {w ? (
              <>
                <button
                  className="icon"
                  title="Lưu dự án"
                  onClick={() => run(save)}
                >
                  <Save size={16} />
                </button>
                <button
                  className="icon"
                  title="Ẩn hiện trợ lý AI"
                  onClick={() => G(!assist)}
                >
                  <PanelRightOpen size={16} />
                </button>
              </>
            ) : (
              <>
                <span className="dot ok" />
                Cục bộ
              </>
            )}
          </div>
        </header>
        {w && desk ? (
          <Context.Provider value={desk}>
            <div
              className="desk-main"
              style={
                {
                  '--assistant-width': panelWidth + 'px',
                } as React.CSSProperties
              }
            >
              <div className="work-column">
                <div className="studio-head">
                  <div>
                    <small>
                      {w.project.kind} · {w.content.metadata.genre}
                    </small>
                    <h1>{names[mod]}</h1>
                  </div>
                  <select
                    aria-label="Phân đoạn đang chọn"
                    value={segmentId}
                    onChange={(e) => S(e.target.value)}
                  >
                    <option value="">Toàn chương</option>
                    {ch!.segments.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.title}
                      </option>
                    ))}
                  </select>
                </div>
                {changed && (
                  <div className="conflict">
                    Tệp đã thay đổi trên đĩa.{' '}
                    <button onClick={() => run(reload)}>Tải lại</button>
                  </div>
                )}
                <div className="studio-scroll" key={mod + cid}>
                  {mod === 'story' ? <Story /> : <Production />}
                </div>
                <Jobs />
              </div>
              {assist && (
                <>
                  <div
                    className="panel-divider"
                    role="separator"
                    aria-orientation="vertical"
                    aria-label="Chiều rộng trợ lý"
                    aria-valuemin={200}
                    aria-valuemax={470}
                    aria-valuenow={panelWidth}
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
                        e.preventDefault()
                        resizePanel(
                          panelWidth + (e.key === 'ArrowLeft' ? 10 : -10),
                        )
                      }
                    }}
                    onPointerDown={(e) => {
                      e.currentTarget.setPointerCapture(e.pointerId)
                    }}
                    onPointerMove={(e) => {
                      if (e.currentTarget.hasPointerCapture(e.pointerId))
                        resizePanel(window.innerWidth - e.clientX)
                    }}
                    onPointerUp={(e) =>
                      e.currentTarget.releasePointerCapture(e.pointerId)
                    }
                  />
                  <Assistant key={mod} />
                </>
              )}
            </div>
          </Context.Provider>
        ) : (
          <main className="main-scroll">
            <Welcome
              home={home}
              create={() => run(() => create())}
              open={() => run(() => open())}
              recent={(p) => run(() => open(p))}
              studio={openStudio}
              sample={(s) => run(() => create(s))}
            />
          </main>
        )}
        <footer className="statusbar">
          <span>
            <i className={'dot ' + (home ? 'ok' : '')} />
            {w
              ? dirty
                ? 'Có thay đổi chưa lưu'
                : 'Đã lưu dự án'
              : 'Chưa mở dự án'}
          </span>
          {w && w.git && (
            <span
              style={{ cursor: 'pointer' }}
              onClick={() => D('git-history')}
              title="Mở lịch sử dự án (Git cục bộ)"
            >
              {w.git.initialized
                ? `Git: ${w.git.branch}${w.git.short_commit ? ' @ ' + w.git.short_commit : ''}${w.git.clean ? '' : ` · ${w.git.pending_count} chưa lưu mốc`}`
                : 'Git: Chưa khởi tạo'}
            </span>
          )}
          {w && w.outdated.length > 0 && (
            <span>{w.outdated.length} tài nguyên cần cập nhật</span>
          )}
          <span>
            <Monitor size={12} />
            {home?.ffmpeg ? 'FFmpeg sẵn sàng' : 'FFmpeg'}
            <i />
            UTF-8
          </span>
        </footer>
      </div>
      {sharedOverlays}
    </div>
  )
}
