import { useEffect, useState } from 'react'
import {
  AlertCircle,
  CheckCircle2,
  GitBranch,
  GitCommitHorizontal,
  GitMerge,
  History,
  PackageCheck,
  RotateCcw,
  Save,
  Tag,
} from 'lucide-react'
import {
  api,
  stamp,
  type GitDiff,
  type GitOverview,
  type OutputBundleStatus,
  type Workspace,
} from './types'

function formatBytes(bytes: number) {
  if (!bytes) return '0 B'
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB'
  return (bytes / (1024 * 1024)).toFixed(2) + ' MB'
}

export function OutputBundleCard({
  bundle,
  onRefresh,
}: {
  bundle?: OutputBundleStatus | null
  onRefresh?: () => void
}) {
  if (!bundle) return null
  const labels: Record<'wav' | 'srt' | 'mp4' | 'kdenlive', string> = {
    wav: 'Âm thanh master (.wav)',
    srt: 'Phụ đề đồng bộ (.srt)',
    mp4: 'Video thành phẩm (.mp4)',
    kdenlive: 'Dự án chỉnh sửa (.kdenlive)',
  }
  return (
    <div
      style={{
        border: '1px solid var(--line, #2a2f3a)',
        borderRadius: 8,
        padding: 12,
        marginTop: 10,
      }}
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 8,
          marginBottom: 8,
        }}
      >
        <strong style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <PackageCheck size={15} />
          Bộ 4 sản phẩm đầu ra
        </strong>
        <span style={{ fontSize: 12 }}>
          {bundle.valid ? (
            <span style={{ color: '#22c55e', display: 'inline-flex', alignItems: 'center', gap: 4 }}>
              <CheckCircle2 size={13} /> Hợp lệ (4/4)
            </span>
          ) : (
            <span style={{ color: '#f59e0b', display: 'inline-flex', alignItems: 'center', gap: 4 }}>
              <AlertCircle size={13} /> {bundle.exists ? 'Cần kiểm tra' : 'Chưa xuất'}
            </span>
          )}
        </span>
      </div>
      {bundle.stem && (
        <div style={{ fontSize: 12, opacity: 0.85, marginBottom: 8 }}>
          Bộ xuất: <code>{bundle.stem}</code>
          {bundle.input_git_commit && (
            <>
              {' '}
              · Commit đầu vào: <code>{bundle.input_git_commit.slice(0, 8)}</code>
            </>
          )}
        </div>
      )}
      <div style={{ display: 'grid', gap: 6 }}>
        {(['wav', 'srt', 'mp4', 'kdenlive'] as const).map((k) => {
          const item = bundle.deliverables?.[k]
          return (
            <div
              key={k}
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                fontSize: 12,
                gap: 8,
              }}
            >
              <span>
                {item?.exists ? '✓ ' : '✗ '}
                <strong>{labels[k]}</strong>
              </span>
              <span style={{ opacity: 0.8 }}>
                {item?.exists
                  ? `${item.path} (${formatBytes(item.size_bytes)})`
                  : 'Chưa có'}
              </span>
            </div>
          )
        })}
      </div>
      {bundle.kdenlive_validation && (
        <div style={{ fontSize: 12, opacity: 0.85, marginTop: 8 }}>
          Kdenlive:{' '}
          {bundle.kdenlive_validation.valid ? 'Hợp lệ' : 'Chưa đạt'} · chế độ:{' '}
          <code>{bundle.kdenlive_validation.verification_mode}</code> ·{' '}
          {bundle.kdenlive_validation.track_count ?? 0} rãnh ·{' '}
          {bundle.kdenlive_validation.editable_clip_count ?? 0} clip chỉnh sửa
        </div>
      )}
      {bundle.errors && bundle.errors.length > 0 && (
        <div style={{ color: '#f87171', fontSize: 12, marginTop: 6 }}>
          {bundle.errors.join(' · ')}
        </div>
      )}
      {onRefresh && (
        <div style={{ marginTop: 8 }}>
          <button type="button" onClick={onRefresh}>
            Kiểm tra lại bộ đầu ra
          </button>
        </div>
      )}
    </div>
  )
}

export function HistoryPanel({
  run,
  notify,
  flushSave,
  onWorkspaceReload,
}: {
  run: (fn: () => Promise<unknown>) => void
  notify: (msg: string, bad?: boolean) => void
  flushSave: () => Promise<Workspace | null>
  onWorkspaceReload: (ws: Workspace) => void
}) {
  const [data, setData] = useState<GitOverview | null>(null)
  const [msg, setMsg] = useState('')
  const [branchKind, setBranchKind] = useState<
    'story' | 'audio' | 'video' | 'fix' | 'experiment'
  >('video')
  const [branchTopic, setBranchTopic] = useState('')
  const [tagName, setTagName] = useState('')
  const [tagMsg, setTagMsg] = useState('')
  const [selectedCommit, setSelectedCommit] = useState('')
  const [compareCommit, setCompareCommit] = useState('')
  const [diff, setDiff] = useState<GitDiff | null>(null)

  const load = async () => {
    const res = await api<GitOverview>('work/git/overview')
    setData(res)
  }

  useEffect(() => {
    run(load)
  }, [])

  const inspectDiff = (revA: string, revB = '') =>
    run(async () => {
      setSelectedCommit(revA)
      const q =
        'work/git/diff?rev_a=' +
        encodeURIComponent(revA) +
        (revB ? '&rev_b=' + encodeURIComponent(revB) : '')
      setDiff(await api<GitDiff>(q))
    })

  if (!data) return <p>Đang tải lịch sử dự án...</p>
  const st = data.status

  if (!st.initialized) {
    return (
      <div style={{ display: 'grid', gap: 12 }}>
        <p>
          Dự án này chưa được khởi tạo kho Git cục bộ. Khởi tạo Git cục bộ (không
          remote, không Git LFS) để theo dõi lịch sử, nhánh và khôi phục an toàn.
        </p>
        <button
          className="primary"
          disabled={data.active_jobs}
          onClick={() =>
            run(async () => {
              const res = await api<{
                overview: GitOverview
                workspace: Workspace
              }>('work/git/init', {})
              setData(res.overview)
              onWorkspaceReload(res.workspace)
              notify('Đã khởi tạo kho Git cục bộ và lưu checkpoint đầu tiên.')
            })
          }
        >
          <GitBranch size={14} />
          Khởi tạo Git cục bộ
        </button>
        <OutputBundleCard
          bundle={data.output_bundle}
          onRefresh={() => run(load)}
        />
      </div>
    )
  }

  return (
    <div style={{ display: 'grid', gap: 14 }}>
      {data.active_jobs && (
        <div
          style={{
            padding: 8,
            borderRadius: 6,
            background: 'rgba(245, 158, 11, 0.14)',
            fontSize: 12,
          }}
        >
          Đang có tác vụ nền chạy. Thao tác chuyển nhánh, hợp nhất và khôi phục tạm
          thời bị khóa để đảm bảo an toàn dữ liệu.
        </div>
      )}

      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          gap: 12,
          fontSize: 13,
          padding: 10,
          borderRadius: 8,
          border: '1px solid var(--line, #2a2f3a)',
        }}
      >
        <span>
          <GitBranch size={13} /> Nhánh: <strong>{st.branch}</strong>
        </span>
        <span>
          <GitCommitHorizontal size={13} /> Commit:{' '}
          <code>{st.short_commit || '—'}</code>
        </span>
        <span>
          Trạng thái:{' '}
          <strong style={{ color: st.clean ? '#22c55e' : '#f59e0b' }}>
            {st.clean ? 'Sạch' : `${st.pending_count} thay đổi chưa checkpoint`}
          </strong>
        </span>
        <span>Kho .git: {formatBytes(st.repo_size_bytes)}</span>
        <span style={{ color: st.remotes.length || st.lfs_detected ? '#f87171' : undefined }}>
          Chế độ: Cục bộ ({st.remotes.length} remote ·{' '}
          {st.lfs_detected ? 'PHÁT HIỆN LFS (bị chặn)' : 'không LFS'})
        </span>
      </div>

      {!st.clean && (
        <div
          style={{
            padding: 10,
            borderRadius: 8,
            border: '1px solid var(--line, #2a2f3a)',
            fontSize: 12,
          }}
        >
          <strong>Thay đổi đang chờ checkpoint:</strong>
          <ul style={{ margin: '6px 0 0 16px', maxHeight: 110, overflowY: 'auto' }}>
            {st.staged.map((f) => (
              <li key={'s-' + f.path}>
                [{f.status}] {f.path}
              </li>
            ))}
            {st.unstaged.map((f) => (
              <li key={'u-' + f.path}>
                [{f.status}] {f.path}
              </li>
            ))}
            {st.untracked.map((p) => (
              <li key={'n-' + p}>[?] {p}</li>
            ))}
          </ul>
        </div>
      )}

      <div style={{ display: 'flex', gap: 8 }}>
        <input
          style={{ flex: 1 }}
          placeholder="Thông điệp checkpoint (vd: story: sua thoai canh 8)"
          value={msg}
          onChange={(e) => setMsg(e.target.value)}
        />
        <button
          className="primary"
          disabled={data.active_jobs || msg.trim().length < 4}
          onClick={() =>
            run(async () => {
              await flushSave()
              const res = await api<{
                result: { committed: boolean; short_commit: string }
                overview: GitOverview
              }>('work/git/checkpoint', { message: msg.trim() })
              setData(res.overview)
              setMsg('')
              notify(
                res.result.committed
                  ? 'Đã lưu checkpoint ' + res.result.short_commit
                  : 'Không có thay đổi mới để lưu checkpoint.',
              )
            })
          }
        >
          <Save size={14} />
          Tạo checkpoint
        </button>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
        <div
          style={{
            border: '1px solid var(--line, #2a2f3a)',
            borderRadius: 8,
            padding: 10,
          }}
        >
          <strong style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 8 }}>
            <GitBranch size={14} /> Nhánh làm việc ({data.branches.branches.length})
          </strong>
          <div style={{ display: 'grid', gap: 6, marginBottom: 8 }}>
            {data.branches.branches.map((b) => (
              <div
                key={b.name}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 6,
                  fontSize: 12,
                }}
              >
                <span>
                  <strong>{b.name}</strong> <code>{b.commit}</code>
                  {b.current ? ' (hiện tại)' : ''}
                </span>
                {!b.current && (
                  <span style={{ display: 'flex', gap: 4 }}>
                    <button
                      disabled={data.active_jobs}
                      onClick={() =>
                        run(async () => {
                          await flushSave()
                          const res = await api<{
                            overview: GitOverview
                            workspace: Workspace
                          }>('work/git/branch/switch', {
                            name: b.name,
                            auto_checkpoint_dirty: false,
                          })
                          setData(res.overview)
                          onWorkspaceReload(res.workspace)
                          notify('Đã chuyển sang nhánh ' + b.name)
                        })
                      }
                    >
                      Chuyển
                    </button>
                    <button
                      disabled={data.active_jobs}
                      onClick={() =>
                        run(async () => {
                          if (!confirm(`Hợp nhất nhánh '${b.name}' vào '${st.branch}'?`))
                            return
                          await flushSave()
                          const res = await api<{
                            overview: GitOverview
                            workspace: Workspace
                          }>('work/git/branch/merge', { source: b.name })
                          setData(res.overview)
                          onWorkspaceReload(res.workspace)
                          notify(`Đã hợp nhất ${b.name} vào ${st.branch}`)
                        })
                      }
                    >
                      <GitMerge size={12} /> Hợp nhất
                    </button>
                  </span>
                )}
              </div>
            ))}
          </div>
          <div style={{ display: 'flex', gap: 6 }}>
            <select
              value={branchKind}
              onChange={(e) =>
                setBranchKind(
                  e.target.value as
                    | 'story'
                    | 'audio'
                    | 'video'
                    | 'fix'
                    | 'experiment',
                )
              }
            >
              <option value="story">work/story/</option>
              <option value="audio">work/audio/</option>
              <option value="video">work/video/</option>
              <option value="fix">fix/</option>
              <option value="experiment">experiment/</option>
            </select>
            <input
              style={{ flex: 1 }}
              placeholder="Tên công việc..."
              value={branchTopic}
              onChange={(e) => setBranchTopic(e.target.value)}
            />
            <button
              disabled={data.active_jobs || !branchTopic.trim()}
              onClick={() =>
                run(async () => {
                  await flushSave()
                  const res = await api<{
                    result: { branch: string }
                    overview: GitOverview
                    workspace: Workspace
                  }>('work/git/branch/create', {
                    kind: branchKind,
                    topic: branchTopic.trim(),
                    checkout: true,
                    auto_checkpoint_dirty: true,
                  })
                  setData(res.overview)
                  onWorkspaceReload(res.workspace)
                  setBranchTopic('')
                  notify('Đã tạo và chuyển sang nhánh ' + res.result.branch)
                })
              }
            >
              Tạo nhánh
            </button>
          </div>
        </div>

        <div
          style={{
            border: '1px solid var(--line, #2a2f3a)',
            borderRadius: 8,
            padding: 10,
          }}
        >
          <strong style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 8 }}>
            <Tag size={14} /> Mốc phiên bản ({data.tags.length})
          </strong>
          <div style={{ display: 'grid', gap: 4, marginBottom: 8, fontSize: 12 }}>
            {data.tags.length === 0 && <span style={{ opacity: 0.7 }}>Chưa có mốc tag.</span>}
            {data.tags.map((t) => (
              <div key={t.name}>
                <strong>{t.name}</strong> <code>{t.commit}</code> — {t.message}
              </div>
            ))}
          </div>
          <div style={{ display: 'flex', gap: 6 }}>
            <input
              style={{ width: 130 }}
              placeholder="vd: pilot-approved"
              value={tagName}
              onChange={(e) => setTagName(e.target.value)}
            />
            <input
              style={{ flex: 1 }}
              placeholder="Ghi chú mốc..."
              value={tagMsg}
              onChange={(e) => setTagMsg(e.target.value)}
            />
            <button
              disabled={!tagName.trim()}
              onClick={() =>
                run(async () => {
                  const res = await api<{ overview: GitOverview }>('work/git/tag', {
                    name: tagName.trim(),
                    message: tagMsg.trim(),
                  })
                  setData(res.overview)
                  setTagName('')
                  setTagMsg('')
                  notify('Đã gắn mốc ' + tagName.trim())
                })
              }
            >
              Gắn mốc
            </button>
          </div>
        </div>
      </div>

      <div
        style={{
          border: '1px solid var(--line, #2a2f3a)',
          borderRadius: 8,
          padding: 10,
        }}
      >
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            marginBottom: 8,
          }}
        >
          <strong style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <History size={14} /> Lịch sử commit ({data.history.length})
          </strong>
          {selectedCommit && (
            <div style={{ display: 'flex', gap: 6, alignItems: 'center', fontSize: 12 }}>
              <select
                value={compareCommit}
                onChange={(e) => {
                  setCompareCommit(e.target.value)
                  inspectDiff(selectedCommit, e.target.value)
                }}
              >
                <option value="">So với commit cha</option>
                {data.history.map((h) => (
                  <option key={h.commit} value={h.commit}>
                    So với {h.short_commit} ({h.subject.slice(0, 28)})
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>
        <div style={{ display: 'grid', gap: 6, maxHeight: 220, overflowY: 'auto' }}>
          {data.history.map((c) => (
            <div
              key={c.commit}
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                gap: 8,
                padding: '6px 8px',
                borderRadius: 6,
                background:
                  selectedCommit === c.commit
                    ? 'rgba(99, 102, 241, 0.16)'
                    : 'transparent',
                fontSize: 12,
              }}
            >
              <div style={{ minWidth: 0 }}>
                <div>
                  <code>{c.short_commit}</code> <strong>{c.subject}</strong>{' '}
                  {c.tags.map((tg) => (
                    <span
                      key={tg}
                      style={{
                        marginLeft: 4,
                        padding: '1px 5px',
                        borderRadius: 4,
                        background: 'rgba(34, 197, 94, 0.2)',
                        fontSize: 11,
                      }}
                    >
                      {tg}
                    </span>
                  ))}
                </div>
                <div style={{ opacity: 0.75 }}>
                  {stamp(c.time)} · {c.files_count} tệp thay đổi
                </div>
              </div>
              <div style={{ display: 'flex', gap: 4, flexShrink: 0 }}>
                <button onClick={() => inspectDiff(c.commit)}>Chi tiết</button>
                <button
                  disabled={data.active_jobs}
                  onClick={() =>
                    run(async () => {
                      if (
                        !confirm(
                          `Khôi phục an toàn về phiên bản ${c.short_commit}? (Lịch sử hiện tại được giữ lại và hạn mức AI không đổi.)`,
                        )
                      )
                        return
                      await flushSave()
                      const res = await api<{
                        overview: GitOverview
                        workspace: Workspace
                      }>('work/git/restore', {
                        ref: c.commit,
                        auto_checkpoint_dirty: true,
                      })
                      setData(res.overview)
                      onWorkspaceReload(res.workspace)
                      notify('Đã khôi phục an toàn từ ' + c.short_commit)
                    })
                  }
                >
                  <RotateCcw size={12} /> Khôi phục
                </button>
                <button
                  disabled={data.active_jobs || c.parents.length === 0}
                  onClick={() =>
                    run(async () => {
                      if (!confirm(`Hoàn tác riêng commit ${c.short_commit}?`))
                        return
                      await flushSave()
                      const res = await api<{
                        overview: GitOverview
                        workspace: Workspace
                      }>('work/git/revert', { ref: c.commit })
                      setData(res.overview)
                      onWorkspaceReload(res.workspace)
                      notify('Đã hoàn tác commit ' + c.short_commit)
                    })
                  }
                >
                  Hoàn tác
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>

      {diff && (
        <div
          style={{
            border: '1px solid var(--line, #2a2f3a)',
            borderRadius: 8,
            padding: 10,
            fontSize: 12,
          }}
        >
          <strong>
            So sánh {diff.from_rev} → {diff.to_rev} ({diff.files_count} tệp)
          </strong>
          <ul style={{ margin: '6px 0', maxHeight: 110, overflowY: 'auto' }}>
            {diff.files.map((f) => (
              <li key={f.status + f.path}>
                <code>[{f.status}]</code> {f.path}
              </li>
            ))}
          </ul>
          {diff.patch_preview && (
            <pre
              style={{
                maxHeight: 140,
                overflow: 'auto',
                padding: 8,
                background: 'rgba(0,0,0,0.25)',
                borderRadius: 6,
                fontSize: 11,
                whiteSpace: 'pre-wrap',
              }}
            >
              {diff.patch_preview}
            </pre>
          )}
        </div>
      )}

      <OutputBundleCard
        bundle={data.output_bundle}
        onRefresh={() => run(load)}
      />
    </div>
  )
}
