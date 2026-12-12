import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  CheckCircle2,
  Film,
  FolderOpen,
  History,
  Image as ImageIcon,
  LoaderCircle,
  Mic,
  Music,
  Pause,
  Play,
  Plus,
  RefreshCw,
  Settings2,
  SlidersHorizontal,
  Sparkles,
  Square,
  Sliders,
  Volume2,
  Wand2,
} from 'lucide-react'
import {
  api,
  displaySpeaker,
  formatClock,
  friendlyError,
  isActiveTake,
  mediaUrl,
  uid,
  type Guide,
  type RecoveryAction,
  type GuidedRun,
  type Home,
  type Line,
  type Shot,
  type Studio,
  type Task,
  type Workspace,
} from '../types'
import { CreatorAssistant } from './CreatorAssistant'
import { FilmSettingsModal } from './FilmSettingsModal'
import { FriendlyVersions } from './FriendlyVersions'
import { SoundtrackModal } from './SoundtrackModal'
import { VoicesModal } from './VoicesModal'
import { Modal } from '../ui'
import { SceneInspector, lineDraft, type LineDraft } from './SceneInspector'

interface Props {
  home: Home
  workspace: Workspace
  chapterId: string
  segmentId: string
  tasks: Task[]
  autoplayExport: boolean
  onConsumeAutoplay: () => void
  onChangeChapter: (cid: string) => void
  onChangeSegment: (sid: string) => void
  onBackHome: () => void
  onWorkspaceUpdated: (w: Workspace) => void
  onSaveWorkspace: () => Promise<Workspace | null>
  onEditWorkspace: (fn: (copy: Workspace) => void) => void
  onStartTask: (body: Record<string, unknown>) => Promise<{ id: string }>
  onOpenSettings: () => void
  onOpenAgentSettings: () => void
  onSwitchExpert: (studio?: Studio) => void
  onNotice: (msg: string, bad?: boolean) => void
}

export function MovieWorkspace({
  home,
  workspace,
  chapterId,
  segmentId,
  tasks,
  autoplayExport,
  onConsumeAutoplay,
  onChangeChapter,
  onChangeSegment,
  onBackHome,
  onWorkspaceUpdated,
  onSaveWorkspace,
  onEditWorkspace,
  onStartTask,
  onOpenSettings,
  onOpenAgentSettings,
  onSwitchExpert,
  onNotice,
}: Props) {
  const [guide, setGuide] = useState<Guide | null>(workspace.guide || null)
  const [activeRun, setActiveRun] = useState<GuidedRun | null>(
    workspace.guide?.active_run || null,
  )
  const [stageMode, setStageMode] = useState<'movie' | 'scene'>('scene')
  const [selectedShotId, setSelectedShotId] = useState('')
  const [inspectLineId, setInspectLineId] = useState('')
  const [inspectShotId, setInspectShotId] = useState('')
  const [editingLineId, setEditingLineId] = useState('')
  const [editingText, setEditingText] = useState('')
  const [savingLine, setSavingLine] = useState(false)
  const [draftText, setDraftText] = useState('')
  const [draftBusy, setDraftBusy] = useState(false)
  const [showAssistant, setShowAssistant] = useState(false)
  const [showVersions, setShowVersions] = useState(false)
  const [showFilmSettings, setShowFilmSettings] = useState(false)
  const [showVoices, setShowVoices] = useState(false)
  const [showSoundtrack, setShowSoundtrack] = useState(false)
  const [shotGenTasks, setShotGenTasks] = useState<Record<string, string>>({})
  const [ideaBusy, setIdeaBusy] = useState(false)
  const [playingLineId, setPlayingLineId] = useState('')
  const [runBusy, setRunBusy] = useState(false)
  const [railOpen, setRailOpen] = useState(false)

  const audioRef = useRef<HTMLAudioElement | null>(null)
  const videoRef = useRef<HTMLVideoElement | null>(null)

  const chapter = workspace.content.chapters[chapterId] || Object.values(workspace.content.chapters)[0]
  const activeSceneId =
    segmentId && chapter?.segments.some((s) => s.id === segmentId)
      ? segmentId
      : chapter?.segments[0]?.id || ''
  const activeSegment = chapter?.segments.find((s) => s.id === activeSceneId) || null
  const sceneShots = useMemo(
    () => (chapter?.storyboard || []).filter((s) => s.segment_id === activeSceneId),
    [chapter?.storyboard, activeSceneId],
  )
  const activeShot =
    sceneShots.find((s) => s.id === selectedShotId) || sceneShots[0] || null

  const [lineDrafts, setLineDrafts] = useState<Record<string, LineDraft>>({})
  const [recordings, setRecordings] = useState<Record<string, string>>({})
  const [updateSheet, setUpdateSheet] = useState<Guide | null>(null)
  const [showProgress, setShowProgress] = useState(false)
  const guideRequest = useRef(0)
  const draftKey = (id: string) => chapterId + '/' + id
  const dirty = Object.keys(lineDrafts).length > 0
  useEffect(() => {
    if (!dirty) return
    const guard = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = '' }
    window.addEventListener('beforeunload', guard)
    return () => window.removeEventListener('beforeunload', guard)
  }, [dirty])
  const canLeave = () => !dirty || window.confirm('Bỏ các chỉnh sửa câu thoại chưa lưu?')
  const clearLineDraft = (id: string) => setLineDrafts((old) => {
    const next = { ...old }
    delete next[draftKey(id)]
    return next
  })

  const speakers = useMemo(() => {
    const ids = new Set(Object.keys(workspace.content.voices))
    for (const ch of workspace.content.characters) ids.add(ch.id)
    for (const seg of chapter?.segments || []) {
      for (const line of seg.lines) if (line.speaker) ids.add(line.speaker)
    }
    if (!ids.size) ids.add('narrator')
    return Array.from(ids, (id) => ({ id, label: displaySpeaker(id, workspace) }))
  }, [workspace, chapter])

  const loadGuide = async () => {
    if (!chapterId) return
    const request = ++guideRequest.current
    try {
      const g = await api<Guide>('work/guide/' + chapterId)
      if (request !== guideRequest.current) return
      setGuide(g)
      setActiveRun((previous) =>
        previous?.chapter_id === chapterId && ['pending', 'running'].includes(previous.status) &&
        (!g.active_run || previous.id === g.active_run.id) ? previous : g.active_run)
      if (autoplayExport && g.last_export?.playable) {
        setStageMode('movie')
        onConsumeAutoplay()
        setTimeout(() => {
          videoRef.current?.play().catch(() => {})
        }, 250)
      } else if (g.last_export?.playable && stageMode === 'scene' && !selectedShotId && !activeSegment) {
        setStageMode('movie')
      }
    } catch {
      // Keep existing state if background refresh briefly fails
    }
  }

  useEffect(() => {
    void loadGuide()
    return () => { guideRequest.current++ }
  }, [chapterId, workspace.revision])

  useEffect(() => {
    if (!activeSceneId && chapter?.segments[0]?.id) {
      onChangeSegment(chapter.segments[0].id)
    }
  }, [activeSceneId, chapter?.segments])

  useEffect(() => {
    if (chapter && !draftText && !chapter.segments.length) {
      setDraftText(chapter.manuscript || workspace.content.metadata.idea || '')
    }
  }, [chapterId, chapter?.segments.length])

  // Poll active guided run smoothly until terminal
  useEffect(() => {
    const runId = activeRun?.id
    const isLive = activeRun && ['pending', 'running'].includes(activeRun.status)
    if (!runId || !isLive || activeRun.chapter_id !== chapterId) return
    let closed = false
    let timer: ReturnType<typeof setTimeout>
    const poll = async () => {
      try {
        const next = await api<GuidedRun>('work/runs/' + runId)
        if (closed) return
        if (['pending', 'running'].includes(next.status)) {
          setActiveRun(next)
        } else {
          const [fresh, g] = await Promise.all([
            api<Workspace>('work/read'), api<Guide>('work/guide/' + chapterId),
          ])
          if (closed) return
          guideRequest.current++
          onWorkspaceUpdated(fresh)
          setGuide(g)
          setActiveRun(g.active_run)
          if (next.status === 'completed') {
            setStageMode('movie')
            onNotice(g.last_export.draft_placeholders ? 'Đã xuất bản nháp có hình tạm.' : 'Đã hoàn thành bản phim mới.')
          } else if (next.status === 'cancelled') {
            onNotice('Đã dừng làm phim. Các phần xong trước đó đã được giữ lại.')
          } else if (next.status === 'failed') {
            onNotice(next.error?.user_message || 'Làm phim tạm dừng do gặp sự cố.', true)
          }
          return
        }
      } catch {
        // Retry transient status and snapshot failures while the run is owned.
      }
      if (!closed) timer = setTimeout(poll, 1000)
    }
    timer = setTimeout(poll, 300)
    return () => { closed = true; clearTimeout(timer) }
  }, [activeRun?.id, activeRun?.status, chapterId])

  const activeTakeForLine = (lineId: string) =>
    workspace.content.assets
      .filter(
        (a) =>
          a.kind === 'audio' &&
          a.chapter_id === chapterId &&
          a.line_id === lineId &&
          isActiveTake(a),
      )
      .at(-1)

  const togglePlayLine = (lineId: string) => {
    const asset = activeTakeForLine(lineId)
    if (!asset) {
      onNotice('Câu này chưa có bản thu giọng. Nhấn “Cập nhật phần đã sửa” hoặc “Thu lại câu này”.')
      return
    }
    const player = audioRef.current
    if (!player) return
    if (playingLineId === lineId && !player.paused) {
      player.pause()
      setPlayingLineId('')
      return
    }
    player.src = mediaUrl(workspace, asset.id)
    player.onended = () => setPlayingLineId('')
    player.play().catch(() => setPlayingLineId(''))
    setPlayingLineId(lineId)
  }

  const saveInlineLine = async (patch: {
    line_id: string
    text: string
    speaker?: string
    emotion?: string
    pause_after_ms?: number
  }) => {
    if (!activeSceneId) throw Error('Hãy chọn lại cảnh chứa câu thoại.')
    setSavingLine(true)
    try {
      const res = await api<Workspace>('work/line/update', {
        chapter_id: chapterId,
        segment_id: activeSceneId,
        line_id: patch.line_id,
        text: patch.text,
        speaker: patch.speaker,
        emotion: patch.emotion,
        pause_after_ms: patch.pause_after_ms,
        expected_revision: workspace.revision,
      })
      onWorkspaceUpdated(res)
      if (res.guide) setGuide(res.guide)
      if (patch.speaker !== undefined) clearLineDraft(patch.line_id)
      setEditingLineId('')
      onNotice('Đã lưu câu thoại.')
      return res.revision
    } catch (e) {
      onNotice(friendlyError(e).message, true)
      throw e
    } finally {
      setSavingLine(false)
    }
  }

  const startQuickDraft = async () => {
    const body = draftText.trim()
    if (!body || draftBusy) return
    setDraftBusy(true)
    try {
      const res = await api<Workspace>('work/project/quick-draft', {
        chapter_id: chapterId,
        manuscript: body,
        expected_revision: workspace.revision,
      })
      onWorkspaceUpdated(res)
      if (res.guide) setGuide(res.guide)
      const firstSeg = res.content.chapters[chapterId]?.segments[0]?.id
      if (firstSeg) onChangeSegment(firstSeg)
      onNotice('Đã chia câu chuyện thành các cảnh phim sẵn sàng thu giọng.')
    } catch (e) {
      onNotice(friendlyError(e).message, true)
    } finally {
      setDraftBusy(false)
    }
  }

  const startGuidedRun = async (kind: 'quick_create' | 'update_changed', includeVisuals?: boolean) => {
    if (runBusy) return
    setRunBusy(true)
    try {
      const saved = (await onSaveWorkspace()) || workspace
      if (kind === 'update_changed') {
        const current = includeVisuals === undefined || updateSheet?.revision !== saved.revision
          ? await api<Guide>('work/guide/' + chapterId) : updateSheet
        const scope = current.update_preview
        if ((includeVisuals === undefined || current !== updateSheet) &&
            (scope.needs_visual_attention || scope.stale_visuals > 0 ||
             scope.missing_voices + scope.stale_voices > 10)) {
          setUpdateSheet(current)
          return
        }
        if (current.revision !== saved.revision) throw Error('Bản đang sửa đã đổi. Hãy mở lại phần cập nhật.')
      }
      setUpdateSheet(null)
      const res = await api<GuidedRun>('work/runs', {
        chapter_id: chapterId,
        kind,
        expected_revision: saved.revision,
        idempotency_key: `${kind}-${saved.revision}-${Date.now()}`,
        include_visuals: includeVisuals ?? true,
        visual_mode: includeVisuals === false ? 'existing_only' : 'auto',
      })
      setActiveRun(res)
      onNotice(
        kind === 'quick_create'
          ? 'Đang tự động thu giọng, căn phụ đề và dựng phim…'
          : 'Đang cập nhật phần đã sửa và xuất lại phim…',
      )
    } catch (e) {
      onNotice(friendlyError(e).message, true)
    } finally {
      setRunBusy(false)
    }
  }

  const cancelRun = async () => {
    if (!activeRun) return
    try {
      const res = await api<GuidedRun>('work/runs/' + activeRun.id + '/cancel', {})
      setActiveRun(res)
      onNotice('Đang dừng quá trình làm phim…')
    } catch (e) {
      onNotice(friendlyError(e).message, true)
    }
  }

  const resumeRun = async () => {
    if (!activeRun || runBusy) return
    setRunBusy(true)
    try {
      const res = await api<GuidedRun>('work/runs/' + activeRun.id + '/resume', {})
      setActiveRun(res)
      onNotice('Đang tiếp tục làm phim từ bước đang dở…')
    } catch (e) {
      onNotice(friendlyError(e).message, true)
    } finally {
      setRunBusy(false)
    }
  }

  const approveExport = async () => {
    try {
      await api('work/qa/approve', {
        gate_id: 'final_release',
        chapter_id: chapterId,
        scope: 'bundle',
        notes: 'Người sáng tạo xác nhận duyệt bản phim trong Xưởng phim.',
      })
      await loadGuide()
      onNotice('Đã duyệt bản phim hiện tại.')
    } catch (e) {
      onNotice(friendlyError(e).message, true)
    }
  }

  const handlePrimaryAction = () => {
    const act = guide?.primary_action
    if (!act || act.disabled) return
    switch (act.id) {
      case 'quick_draft':
        if (draftText.trim()) void startQuickDraft()
        else {
          const el = document.getElementById('cr-empty-story')
          el?.focus()
        }
        return
      case 'develop_idea':
        void startDevelopIdea()
        return
      case 'review_proposal':
        setShowAssistant(true)
        return
      case 'quick_create':
        void startGuidedRun('quick_create')
        return
      case 'update_changed':
        void startGuidedRun('update_changed')
        return
      case 'review_candidates': {
        const candidate = workspace.content.assets.find((a) =>
          a.chapter_id === chapterId && a.parameters?.lifecycle_status === 'candidate' &&
          !a.parameters?.placeholder && (a.line_id || a.parameters?.shot_id) &&
          chapter.segments.some((seg) => seg.id === a.segment_id))
        if (candidate) {
          onChangeSegment(candidate.segment_id)
          setShowAssistant(false)
          setInspectLineId(candidate.line_id || '')
          setInspectShotId(String(candidate.parameters?.shot_id || ''))
        } else if (canLeave()) {
          onSwitchExpert('visual')
        }
        return
      }
      case 'review_export':
      case 'play_export':
        setStageMode('movie')
        setTimeout(() => {
          videoRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' })
          videoRef.current?.play().catch(() => {})
        }, 120)
        return
      case 'resume_run':
        void resumeRun()
        return
      case 'view_run':
        setShowProgress(true)
        return
      default:
        void loadGuide()
    }
  }

  const rerecordLine = async (line: Line) => {
    const revision = await saveInlineLine({
      line_id: line.id, text: line.text, speaker: line.speaker,
      emotion: line.emotion, pause_after_ms: line.pause_ms,
    })
    const provider = workspace.content.metadata.speech_provider
    const speechProvider =
      provider && !['auto', 'local'].includes(provider) ? provider : 'vieneu'
    const task = await onStartTask({
      kind: 'media', media: 'speech', expected_revision: revision,
      provider: speechProvider,
      chapter_id: chapterId, segment_id: activeSceneId, line_id: line.id,
      auto_promote: !activeTakeForLine(line.id),
    })
    setRecordings((old) => ({ ...old, [draftKey(line.id)]: task.id }))
  }

  const recordingTaskId = recordings[draftKey(inspectLineId)] || tasks.find((t) =>
    t.params.line_recording && t.params.chapter_id === chapterId && t.params.line_id === inspectLineId)?.id
  const recordingTask = tasks.find((t) => t.id === recordingTaskId)
  useEffect(() => {
    if (recordingTask?.status !== 'completed') return
    let alive = true
    api<Workspace>('work/read').then((fresh) => {
      if (alive) { onWorkspaceUpdated(fresh); void loadGuide() }
    }).catch((e) => { if (alive) onNotice(friendlyError(e).message, true) })
    return () => { alive = false }
  }, [recordingTaskId, recordingTask?.status])

  const promoteTake = async (assetId: string, currentActiveAssetId?: string) => {
    try {
      const res = await api<{ workspace?: Workspace }>(`work/assets/${assetId}/promote`, {
        supersedes: currentActiveAssetId || undefined, remove_superseded: false,
      })
      onWorkspaceUpdated(res.workspace || await api<Workspace>('work/read'))
      await loadGuide()
      onNotice('Đã chọn bản thu này làm giọng chính trong phim.')
    } catch (e) {
      onNotice(friendlyError(e).message, true)
    }
  }

  const startDevelopIdea = async () => {
    if (ideaBusy) return
    setIdeaBusy(true)
    try {
      await api('work/project/develop-idea', {
        chapter_id: chapterId,
        idea: draftText.trim() || workspace.content.metadata.idea || '',
        provider: 'agy',
      })
      setShowAssistant(true)
      setInspectLineId('')
      setInspectShotId('')
      onNotice('AI đang phát triển kịch bản từ ý tưởng của bạn. Xem đề xuất ở bảng Trợ lý AI.')
    } catch (e) {
      onNotice(friendlyError(e).message, true)
    } finally {
      setIdeaBusy(false)
    }
  }

  const assignVoiceQuick = async (speaker: string, vieneuVoice: string) => {
    const saved = (await onSaveWorkspace()) || workspace
    const cur = saved.content.voices[speaker]
    const res = await api<{ workspace: Workspace; guide: Guide }>('work/voices/assign', {
      chapter_id: chapterId,
      speaker,
      vieneu_voice: vieneuVoice,
      speed: cur?.speed || 1,
      style: cur?.style || '',
      expected_revision: saved.revision,
    })
    onWorkspaceUpdated(res.workspace)
    setGuide(res.guide)
    onNotice(`Đã chọn giọng “${vieneuVoice || 'Mặc định'}” cho ${displaySpeaker(speaker, res.workspace)}.`)
  }

  const generateShotVisual = async (
    shot: Shot,
    mode: 'ai' | 'editorial_graphic',
    promptText: string,
  ) => {
    const saved = (await onSaveWorkspace()) || workspace
    const res = await api<{
      workspace?: Workspace
      guide?: Guide
      id?: string
      task?: { id: string }
    }>('work/shot/generate-image', {
      chapter_id: chapterId,
      segment_id: shot.segment_id,
      shot_id: shot.id,
      mode,
      prompt: promptText,
      expected_revision: saved.revision,
    })
    const taskId = res.id || res.task?.id
    if (res.workspace) {
      onWorkspaceUpdated(res.workspace)
      if (res.guide) setGuide(res.guide)
      onNotice('Đã tạo đồ họa nội dung mới cho khung hình này.')
    } else if (taskId) {
      setShotGenTasks((old) => ({ ...old, [shot.id]: taskId }))
      onNotice('AI đang tạo hình ảnh mới cho khung hình này…')
    }
  }

  const shotGenTaskId = inspectShotId ? shotGenTasks[inspectShotId] || '' : ''
  const shotGenTask = tasks.find((t) => t.id === shotGenTaskId)
  useEffect(() => {
    if (shotGenTask?.status !== 'completed') return
    let alive = true
    api<Workspace>('work/read')
      .then((fresh) => {
        if (alive) {
          onWorkspaceUpdated(fresh)
          void loadGuide()
          onNotice('Đã tạo xong hình ảnh AI mới. Bạn có thể xem và chọn dùng ngay.')
        }
      })
      .catch((e) => {
        if (alive) onNotice(friendlyError(e).message, true)
      })
    return () => {
      alive = false
    }
  }, [shotGenTaskId, shotGenTask?.status])

  const replaceShotImage = async (shot: Shot) => {
    try {
      const picked = await api<{ grant?: string }>('pick', { kind: 'media' })
      if (!picked.grant) return
      const saved = (await onSaveWorkspace()) || workspace
      const res = await api<{ workspace: Workspace; guide: Guide }>('work/shot/replace-image', {
        grant: picked.grant, chapter_id: chapterId, segment_id: shot.segment_id,
        shot_id: shot.id, expected_revision: saved.revision,
      })
      onWorkspaceUpdated(res.workspace)
      setGuide(res.guide)
      onNotice('Đã cập nhật hình ảnh cho khung hình này.')
    } catch (e) {
      onNotice(friendlyError(e).message, true)
    }
  }

  const addNewScene = () => {
    const newId = 's-' + uid().slice(0, 6)
    const lineId = newId + '-l01'
    const shotId = newId + '-sh01'
    const nextNum = (chapter?.segments.length || 0) + 1
    const silent = guide?.production_profile
      ? !guide.production_profile.uses_speech
      : workspace.content.metadata.narration_mode === 'none'
    onEditWorkspace((copy) => {
      const ch = copy.content.chapters[chapterId]
      if (!ch) return
      ch.segments.push({
        id: newId,
        title: `Cảnh ${nextNum}`,
        stage: '',
        manuscript: '',
        lines: silent
          ? []
          : [
              {
                id: lineId,
                kind: 'narration',
                speaker: 'narrator',
                text: 'Nhập lời kể hoặc lời thoại cho cảnh mới tại đây.',
                emotion: 'Tự nhiên',
                pause_ms: 350,
              },
            ],
        visual_cues: '',
        audio_cues: '',
        characters: [],
        backgrounds: [],
      })
      ch.storyboard.push({
        id: shotId,
        segment_id: newId,
        line_id: silent ? '' : lineId,
        description: `Khung hình mở đầu cảnh ${nextNum}`,
        prompt: '',
        effect: 'zoom-in',
        duration_ms: 4000,
        asset_id: '',
      })
    })
    onChangeSegment(newId)
    if (!silent) {
      setEditingLineId(lineId)
      setEditingText('Nhập lời kể hoặc lời thoại cho cảnh mới tại đây.')
    } else {
      setSelectedShotId(shotId)
      setInspectShotId(shotId)
    }
  }

  const revealOutput = async () => {
    try {
      await api('work/reveal', { path: 'output/' + (guide?.last_export.file_name || '') })
    } catch (e) {
      onNotice(friendlyError(e).message, true)
    }
  }

  const inspectBlockedShot = (g: Guide) => {
    const preview = g.update_preview
    const sid = preview.first_blocked_scene_id || activeSceneId
    const shot = chapter.storyboard.find((sh) => sh.id === preview.first_blocked_shot_id) ||
      chapter.storyboard.find((sh) => sh.segment_id === sid)
    onChangeSegment(sid)
    setStageMode('scene')
    setShowAssistant(false)
    setInspectLineId('')
    setSelectedShotId(shot?.id || '')
    setInspectShotId(shot?.id || '')
    setUpdateSheet(null)
    return shot
  }

  const recoverFrom = (action: RecoveryAction) => {
    switch (action) {
      case 'configure_voice':
        setShowVoices(true)
        break
      case 'open_settings': onOpenSettings(); break
      case 'configure_provider':
      case 'review_quota':
      case 'open_agents': onOpenAgentSettings(); break
      case 'view_versions': setShowVersions(true); break
      case 'review_export': setStageMode('movie'); void revealOutput(); break
      case 'view_run': setShowProgress(true); break
      case 'resume_run': void resumeRun(); break
      case 'choose_file': {
        const shot = guide && inspectBlockedShot(guide)
        if (shot) void replaceShotImage(shot)
        else if (canLeave()) onSwitchExpert('visual')
        break
      }
      case 'review_changes':
        void loadGuide()
        setStageMode('scene')
        document.querySelector<HTMLElement>('.cr-scene-desk')?.focus()
        break
    }
  }

  const inspectedLine =
    activeSegment?.lines.find((l) => l.id === inspectLineId) || null
  const inspectedShot =
    sceneShots.find((s) => s.id === inspectShotId) || null

  const totalDurationSec = useMemo(
    () => (guide?.scenes || []).reduce((acc, s) => acc + (s.duration_sec || 0), 0),
    [guide?.scenes],
  )

  const pendingProposalsCount = tasks.filter(
    (t) =>
      t.kind === 'agent' &&
      !t.review &&
      t.status === 'completed' &&
      t.result?.proposal &&
      Object.keys(t.result.proposal).some((k) => k !== 'reply'),
  ).length

  const isRunning = Boolean(activeRun && ['pending', 'running'].includes(activeRun.status))
  const aspectRatio =
    guide?.production_profile?.aspect_ratio ||
    workspace.content.metadata.aspect_ratio ||
    '16:9'
  const usesSpeech = guide?.production_profile
    ? guide.production_profile.uses_speech
    : workspace.content.metadata.narration_mode !== 'none'
  const surfaceOwnsPrimary = Boolean(
    showFilmSettings ||
      showVoices ||
      showSoundtrack ||
      showVersions ||
      showAssistant ||
      updateSheet ||
      inspectedLine ||
      inspectedShot ||
      editingLineId ||
      !chapter?.segments.length,
  )
  const statusTone =
    guide?.state === 'ready'
      ? 'cr-pill-ok'
      : guide?.state === 'damaged' || guide?.state === 'blocked'
        ? 'cr-pill-err'
        : guide?.state === 'running'
          ? 'cr-pill-info'
          : 'cr-pill-warn'

  return (
    <div className="cr-shell cr-workspace-shell">
      <audio ref={audioRef} hidden />

      <header className="cr-topbar">
        <div className="cr-topbar-left">
          <button
            type="button"
            className="cr-btn cr-btn-ghost cr-btn-sm"
            onClick={() => { if (canLeave()) onBackHome() }}
          >
            <ArrowLeft size={15} />
            Phim của tôi
          </button>
          <span className="cr-sep" aria-hidden="true" />
          <h1 className="cr-movie-title">{workspace.project.title}</h1>
          {workspace.project.chapters.length > 1 && (
            <select
              aria-label="Chọn tập phim"
              className="cr-chapter-select"
              value={chapterId}
              onChange={(e) => onChangeChapter(e.target.value)}
            >
              {workspace.project.chapters.map((ch) => (
                <option key={ch.id} value={ch.id}>
                  {ch.title}
                </option>
              ))}
            </select>
          )}
          {guide && (
            <span className={`cr-pill ${statusTone}`} role="status">
              {isRunning && <LoaderCircle size={12} className="spin" />}
              {guide.status_label}
            </span>
          )}
        </div>

        <div className="cr-topbar-actions">
          {guide?.primary_action &&
            !(guide.state === 'idea_needs_script' && !chapter?.segments.length) && (
            <button
              type="button"
              className={`cr-btn ${surfaceOwnsPrimary ? 'cr-btn-subtle' : 'cr-btn-primary'}`}
              disabled={guide.primary_action.disabled || runBusy || draftBusy || ideaBusy}
              onClick={handlePrimaryAction}
            >
              {isRunning || ideaBusy ? (
                <LoaderCircle size={15} className="spin" />
              ) : guide.primary_action.id === 'play_export' ||
                guide.primary_action.id === 'review_export' ? (
                <Play size={15} />
              ) : guide.primary_action.id === 'update_changed' ? (
                <RefreshCw size={15} />
              ) : (
                <Wand2 size={15} />
              )}
              {guide.primary_action.label}
            </button>
          )}

          <button
            type="button"
            className="cr-btn cr-btn-ghost cr-btn-sm"
            aria-label="Thiết lập định dạng & phong cách phim"
            title="Thiết lập khung hình, thể loại, phong cách"
            onClick={() => setShowFilmSettings(true)}
          >
            <Sliders size={15} />
            <span className="cr-hide-compact">Thiết lập</span>
          </button>

          {usesSpeech && (
            <button
              type="button"
              className="cr-btn cr-btn-ghost cr-btn-sm"
              aria-label="Chọn giọng đọc trong phim"
              title="Chọn & nghe thử giọng đọc từng nhân vật"
              onClick={() => setShowVoices(true)}
            >
              <Mic size={15} />
              <span className="cr-hide-compact">Giọng đọc</span>
            </button>
          )}

          <button
            type="button"
            className="cr-btn cr-btn-ghost cr-btn-sm"
            aria-label="Nhạc nền"
            title="Nhạc nền & âm lượng"
            onClick={() => setShowSoundtrack(true)}
          >
            <Music size={15} />
            <span className="cr-hide-compact">Nhạc nền</span>
          </button>

          <button
            type="button"
            className="cr-btn cr-btn-ghost cr-btn-sm"
            aria-label="Lịch sử bản lưu"
            title="Lịch sử bản lưu"
            onClick={() => setShowVersions(true)}
          >
            <History size={15} />
            <span className="cr-hide-compact">Bản lưu</span>
          </button>

          <button
            type="button"
            className={`cr-btn cr-btn-ghost cr-btn-sm ${showAssistant ? 'is-active' : ''}`}
            aria-label="Trợ lý AI"
            title="Trợ lý AI"
            onClick={() => {
              setShowAssistant((v) => !v)
              setInspectLineId('')
              setInspectShotId('')
            }}
          >
            <Sparkles size={15} />
            <span className="cr-hide-compact">Trợ lý AI</span>
            {pendingProposalsCount > 0 && (
              <span className="cr-badge-dot">{pendingProposalsCount}</span>
            )}
          </button>

          <button
            type="button"
            className="cr-icon-btn"
            aria-label="Cài đặt"
            title="Cài đặt"
            onClick={onOpenSettings}
          >
            <Settings2 size={16} />
          </button>

          <button
            type="button"
            className="cr-btn cr-btn-ghost cr-btn-sm"
            title="Mở giao diện chuyên sâu (Timeline, Rig, Git, Kdenlive)"
            onClick={() => { if (canLeave()) onSwitchExpert('visual') }}
          >
            <SlidersHorizontal size={15} />
            <span className="cr-hide-compact">Công cụ nâng cao</span>
          </button>
        </div>
      </header>

      <div className="cr-workspace-body">
        <aside className={`cr-scene-rail ${railOpen ? 'is-open' : ''}`} aria-label="Danh sách cảnh phim">
          <div className="cr-rail-head">
            <div>
              <h2>Cảnh phim</h2>
              <span className="cr-rail-summary">
                {(guide?.scenes.length || chapter?.segments.length || 0)} cảnh
                {totalDurationSec > 0 ? ` · ${formatClock(totalDurationSec)}` : ''}
              </span>
            </div>
            <button
              type="button"
              className="cr-icon-btn"
              aria-label="Thêm cảnh mới"
              title="Thêm cảnh mới"
              onClick={addNewScene}
            >
              <Plus size={16} />
            </button>
          </div>

          <div className="cr-scene-list">
            {(guide?.scenes || []).map((sc) => {
              const selected = sc.segment_id === activeSceneId
              return (
                <button
                  type="button"
                  key={sc.segment_id}
                  className={`cr-scene-item ${selected ? 'is-selected' : ''}`}
                  onClick={() => {
                    onChangeSegment(sc.segment_id)
                    setSelectedShotId('')
                    setInspectLineId('')
                    setInspectShotId('')
                    setRailOpen(false)
                  }}
                >
                  <div className="cr-scene-thumb">
                    {sc.thumb_url ? (
                      <img src={sc.thumb_url} alt={sc.title} />
                    ) : (
                      <span className="cr-scene-thumb-empty" aria-hidden="true">
                        <ImageIcon size={16} />
                      </span>
                    )}
                    <span className="cr-scene-idx">{sc.index}</span>
                  </div>
                  <div className="cr-scene-meta">
                    <strong>{sc.title}</strong>
                    <div className="cr-scene-sub">
                      <span>{sc.duration_sec > 0 ? formatClock(sc.duration_sec) : `${sc.line_count} câu`}</span>
                      <span
                        className={`cr-scene-dot ${
                          sc.status === 'ready'
                            ? 'is-ok'
                            : sc.has_pending_candidates
                              ? 'is-info'
                              : 'is-warn'
                        }`}
                      >
                        {sc.status_label}
                      </span>
                    </div>
                  </div>
                </button>
              )
            })}
          </div>
        </aside>

        <main className="cr-stage-column">
          {activeRun && (isRunning || ['paused', 'draft_changed', 'failed', 'interrupted', 'cancelled'].includes(activeRun.status)) && (
            <section
              className={`cr-run-banner ${activeRun.status === 'failed' ? 'is-err' : ''}`}
              aria-live="polite"
            >
              <div className="cr-run-head">
                <div>
                  <strong>{activeRun.stage_label || 'Đang xử lý phim'}</strong>
                  <p>{activeRun.saved_summary || guide?.cost_notice}</p>
                </div>
                <div className="cr-run-actions">
                  {isRunning ? (
                    <button
                      type="button"
                      className="cr-btn cr-btn-ghost cr-btn-sm"
                      onClick={() => void cancelRun()}
                    >
                      <Square size={13} />
                      Dừng lại
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="cr-btn cr-btn-subtle cr-btn-sm"
                      disabled={runBusy}
                      onClick={() => void resumeRun()}
                    >
                      <Play size={13} />
                      Tiếp tục
                    </button>
                  )}
                </div>
              </div>
              <div className="cr-progress-track" role="progressbar" aria-valuenow={activeRun.progress_pct} aria-valuemin={0} aria-valuemax={100}>
                <div
                  className="cr-progress-fill"
                  style={{ width: `${Math.max(4, Math.min(100, activeRun.progress_pct || 0))}%` }}
                />
              </div>
              {activeRun.paused_reason === 'candidate_review' && <button type="button"
                className="cr-btn cr-btn-subtle" onClick={() => {
                  onChangeSegment(activeRun.review_segment_id || activeSceneId)
                  setShowAssistant(false)
                  setInspectShotId('')
                  setInspectLineId(activeRun.review_line_id || '')
                }}>Nghe và chọn bản thu</button>}
              {activeRun.paused_reason && activeRun.paused_reason !== 'candidate_review' && <p>{activeRun.paused_reason}</p>}
              {activeRun.error?.user_message && (
                <p className="cr-run-error">{activeRun.error.user_message}</p>
              )}
            </section>
          )}

          {guide && guide.blocking_reasons.length > 0 && !isRunning && (
            <section className="cr-blocker-banner" role="alert">
              <AlertTriangle size={18} aria-hidden="true" />
              <div className="cr-blocker-copy">
                <strong>{guide.blocking_reasons[0].title}</strong>
                <p>{guide.blocking_reasons[0].message}</p>
              </div>
              <button
                type="button"
                className="cr-btn cr-btn-subtle cr-btn-sm"
                onClick={() => recoverFrom(guide.blocking_reasons[0].recovery_action)}
              >
                {guide.blocking_reasons[0].recovery_label || 'Kiểm tra lại'}
              </button>
            </section>
          )}

          {(Boolean(chapter?.segments.length) || Boolean(guide?.last_export?.playable)) && (
          <section className="cr-theater" aria-label="Màn hình xem phim">
            <div className="cr-theater-bar">
              <div className="cr-mode-tabs" role="tablist">
                {guide?.last_export?.playable && (
                  <button
                    type="button"
                    role="tab"
                    aria-selected={stageMode === 'movie'}
                    className={`cr-tab ${stageMode === 'movie' ? 'is-active' : ''}`}
                    onClick={() => setStageMode('movie')}
                  >
                    <Film size={14} />
                    Bản phim đã xuất · {formatClock(guide.last_export.duration_sec)}
                  </button>
                )}
                <button
                  type="button"
                  role="tab"
                  aria-selected={stageMode === 'scene'}
                  className={`cr-tab ${stageMode === 'scene' ? 'is-active' : ''}`}
                  onClick={() => setStageMode('scene')}
                >
                  <ImageIcon size={14} />
                  {activeSegment ? `Khung hình · ${activeSegment.title}` : 'Khung hình cảnh'}
                </button>
              </div>

              <div className="cr-theater-actions">
                {guide?.last_export?.playable && (
                  <>
                    <button
                      type="button"
                      className="cr-btn cr-btn-ghost cr-btn-sm"
                      onClick={() => void revealOutput()}
                    >
                      <FolderOpen size={14} />
                      Mở thư mục phim
                    </button>
                    {!guide.last_export.draft_placeholders && !guide.last_export.qa_approved &&
                      guide.last_export.freshness === 'CURRENT' && (
                        <button
                          type="button"
                          className="cr-btn cr-btn-subtle cr-btn-sm"
                          onClick={() => void approveExport()}
                        >
                          <CheckCircle2 size={14} />
                          Duyệt bản phim
                        </button>
                      )}
                  </>
                )}
              </div>
            </div>

            <div className="cr-theater-frame" data-aspect={aspectRatio}>
              {stageMode === 'movie' && guide?.last_export?.playable ? (
                <video
                  ref={videoRef}
                  controls
                  playsInline
                  src={guide.last_export.mp4_url}
                  className="cr-video-player"
                />
              ) : activeShot?.asset_id ? (
                <img
                  src={mediaUrl(workspace, activeShot.asset_id)}
                  alt={activeShot.description || activeSegment?.title || 'Khung hình phim'}
                  className="cr-stage-img"
                />
              ) : (
                <div className="cr-stage-empty">
                  <Film size={28} aria-hidden="true" />
                  <div>
                    <strong>
                      {chapter?.segments.length
                        ? 'Sẵn sàng tạo giọng đọc và hình ảnh cho phim'
                        : 'Nhập câu chuyện bên dưới để tạo cảnh đầu tiên'}
                    </strong>
                    <p>{guide?.cost_notice || 'Giọng đọc, phụ đề và xuất phim chạy ngay trên máy của bạn.'}</p>
                  </div>
                </div>
              )}
            </div>

            {guide?.last_export?.playable && guide.last_export.freshness === 'STALE' && (
              <div className="cr-dual-truth-note">
                <span>
                  Bản phim gần nhất vẫn xem được ngay (<strong>{formatClock(guide.last_export.duration_sec)}</strong>) và không bị ghi đè.
                  Bản đang sửa có thay đổi mới — nhấn <strong>“{guide.primary_action.label}”</strong> ở thanh trên khi sẵn sàng xuất lại.
                </span>
                {guide.primary_action.id !== 'update_changed' && (
                  <button
                    type="button"
                    className="cr-btn cr-btn-subtle cr-btn-sm"
                    disabled={isRunning || runBusy}
                    onClick={() => void startGuidedRun('update_changed')}
                  >
                    <RefreshCw size={13} />
                    Cập nhật phần đã sửa
                  </button>
                )}
              </div>
            )}
          </section>
          )}

          <section className="cr-scene-desk" tabIndex={-1} aria-label="Nội dung cảnh đang chọn">
            {!chapter?.segments.length ? (
              guide?.state === 'idea_needs_script' ? (
                <div className="cr-empty-story-box">
                  <h2>Ý tưởng đã lưu — sẵn sàng phát triển kịch bản</h2>
                  <p className="cr-muted">
                    Hệ thống không tự đọc nguyên câu yêu cầu của bạn thành lời thuyết minh. Hãy nhờ AI viết thành kịch bản chi tiết theo khung hình <strong>{aspectRatio}</strong> để bạn duyệt trước, hoặc dán kịch bản có sẵn bên dưới.
                  </p>
                  <textarea
                    id="cr-empty-story"
                    rows={5}
                    value={draftText}
                    onChange={(e) => setDraftText(e.target.value)}
                    placeholder="Chỉnh sửa ý tưởng hoặc dán kịch bản có sẵn…"
                  />
                  <div className="cr-empty-story-actions">
                    <button
                      type="button"
                      className="cr-btn cr-btn-primary"
                      disabled={!draftText.trim() || ideaBusy}
                      onClick={() => void startDevelopIdea()}
                    >
                      {ideaBusy ? <LoaderCircle size={15} className="spin" /> : <Sparkles size={15} />}
                      {ideaBusy ? 'AI đang viết kịch bản…' : 'Phát triển kịch bản bằng AI'}
                    </button>
                    <button
                      type="button"
                      className="cr-btn cr-btn-subtle"
                      disabled={!draftText.trim() || draftBusy}
                      onClick={() => void startQuickDraft()}
                    >
                      <Wand2 size={15} />
                      {draftBusy ? 'Đang chia cảnh…' : 'Dùng trực tiếp làm kịch bản'}
                    </button>
                  </div>
                </div>
              ) : (
                <div className="cr-empty-story-box">
                  <h2>Viết hoặc dán nội dung video của bạn</h2>
                  <p className="cr-muted">
                    Chia mỗi đoạn thành một cảnh ngắn. Nhấn nút bên dưới để ứng dụng tự tách cảnh phù hợp với định dạng <strong>{aspectRatio}</strong>.
                  </p>
                  <textarea
                    id="cr-empty-story"
                    rows={6}
                    value={draftText}
                    onChange={(e) => setDraftText(e.target.value)}
                    placeholder="Nhập kịch bản hoặc mô tả các khung hình tại đây…"
                  />
                  <div className="cr-empty-story-actions">
                    <button
                      type="button"
                      className="cr-btn cr-btn-primary"
                      disabled={!draftText.trim() || draftBusy}
                      onClick={() => void startQuickDraft()}
                    >
                      <Wand2 size={15} />
                      {draftBusy ? 'Đang chia cảnh…' : 'Chia cảnh ngay'}
                    </button>
                  </div>
                </div>
              )
            ) : activeSegment ? (
              <>
                <div className="cr-scene-desk-head">
                  <div>
                    <h2>{activeSegment.title}</h2>
                    <span className="cr-muted">
                      {usesSpeech
                        ? `${activeSegment.lines.length} câu lời đọc · ${sceneShots.length} khung hình · ${aspectRatio}`
                        : `Video không lời · ${sceneShots.length} khung hình · ${aspectRatio}`}
                    </span>
                  </div>
                  <div className="cr-scene-desk-actions">
                    <button
                      type="button"
                      className="cr-btn cr-btn-subtle cr-btn-sm"
                      onClick={() => {
                        setShowAssistant(true)
                        setInspectLineId('')
                        setInspectShotId('')
                      }}
                    >
                      <Sparkles size={14} />
                      Nhờ trợ lý sửa cảnh này
                    </button>
                  </div>
                </div>

                <div className="cr-line-list">
                  {activeSegment.lines.map((line) => {
                    const take = activeTakeForLine(line.id)
                    const isPlaying = playingLineId === line.id
                    const isEditing = editingLineId === line.id
                    const isInspected = inspectLineId === line.id

                    return (
                      <div
                        key={line.id}
                        className={`cr-line-row ${isInspected ? 'is-selected' : ''}`}
                      >
                        <button
                          type="button"
                          className={`cr-play-line-btn ${take ? 'has-audio' : ''} ${isPlaying ? 'is-playing' : ''}`}
                          aria-label={isPlaying ? 'Tạm dừng câu này' : `Nghe câu của ${displaySpeaker(line.speaker, workspace)}`}
                          title={take ? 'Nghe bản thu hiện tại' : 'Chưa có bản thu giọng'}
                          onClick={() => togglePlayLine(line.id)}
                        >
                          {isPlaying ? <Pause size={14} /> : take ? <Play size={14} /> : <Volume2 size={14} />}
                        </button>

                        <div className="cr-line-content">
                          <div className="cr-line-speaker-row">
                            <span className="cr-speaker-tag">{displaySpeaker(line.speaker, workspace)}</span>
                            {line.emotion && line.emotion !== 'Tự nhiên' && (
                              <span className="cr-emotion-tag">{line.emotion}</span>
                            )}
                          </div>

                          {isEditing ? (
                            <div className="cr-inline-editor">
                              <textarea
                                aria-label="Sửa nội dung câu thoại"
                                rows={2}
                                value={editingText}
                                autoFocus
                                onChange={(e) => setEditingText(e.target.value)}
                              />
                              <div className="cr-inline-editor-actions">
                                <button
                                  type="button"
                                  className="cr-btn cr-btn-primary cr-btn-sm"
                                  disabled={savingLine || !editingText.trim()}
                                  onClick={() =>
                                    void saveInlineLine({
                                      line_id: line.id,
                                      text: editingText.trim(),
                                    })
                                  }
                                >
                                  <Check size={13} />
                                  {savingLine ? 'Đang lưu…' : 'Lưu câu'}
                                </button>
                                <button
                                  type="button"
                                  className="cr-btn cr-btn-ghost cr-btn-sm"
                                  disabled={savingLine}
                                  onClick={() => setEditingLineId('')}
                                >
                                  Hủy
                                </button>
                              </div>
                            </div>
                          ) : (
                            <button
                              type="button"
                              className="cr-line-text-btn"
                              onClick={() => {
                                setEditingLineId(line.id)
                                setEditingText(line.text)
                              }}
                              title="Nhấn để sửa trực tiếp lời đọc"
                            >
                              {line.text}
                            </button>
                          )}
                        </div>

                        <div className="cr-line-row-actions">
                          <button
                            type="button"
                            className="cr-btn cr-btn-ghost cr-btn-sm"
                            onClick={() => {
                              setShowAssistant(false)
                              setInspectShotId('')
                              setInspectLineId(isInspected ? '' : line.id)
                            }}
                          >
                            Chỉnh giọng
                          </button>
                        </div>
                      </div>
                    )
                  })}
                </div>

                {sceneShots.length > 0 && (
                  <div className="cr-shot-strip-section">
                    <h3>Khung hình trong cảnh</h3>
                    <div className="cr-shot-strip" data-aspect={aspectRatio}>
                      {sceneShots.map((sh, i) => {
                        const selected = activeShot?.id === sh.id && stageMode === 'scene'
                        return (
                          <button
                            type="button"
                            key={sh.id}
                            className={`cr-shot-tile ${selected ? 'is-selected' : ''}`}
                            onClick={() => {
                              setSelectedShotId(sh.id)
                              setStageMode('scene')
                              setShowAssistant(false)
                              setInspectLineId('')
                              setInspectShotId(sh.id)
                            }}
                          >
                            <div className="cr-shot-tile-img">
                              {sh.asset_id ? (
                                <img src={mediaUrl(workspace, sh.asset_id)} alt={sh.description || `Khung ${i + 1}`} />
                              ) : (
                                <ImageIcon size={18} aria-hidden="true" />
                              )}
                            </div>
                            <span>{sh.description ? sh.description.slice(0, 42) : `Khung hình ${i + 1}`}</span>
                          </button>
                        )
                      })}
                    </div>
                  </div>
                )}
              </>
            ) : null}
          </section>
        </main>

        {(inspectedLine || inspectedShot) && !showAssistant && (
          <SceneInspector
            key={draftKey(inspectLineId || inspectShotId)}
            workspace={workspace}
            chapterId={chapterId}
            segmentId={activeSceneId}
            line={inspectedLine}
            shot={inspectedShot}
            speakers={speakers}
            voicePresets={home.media_policy?.vieneu_voices}
            draft={lineDrafts[draftKey(inspectLineId)]}
            recordingTaskId={recordingTaskId}
            recordingTask={recordingTask}
            shotGenTaskId={shotGenTaskId}
            shotGenTask={shotGenTask}
            onDraft={(fields) => {
              if (!inspectedLine) return
              if (JSON.stringify(fields) === JSON.stringify(lineDraft(inspectedLine))) clearLineDraft(inspectLineId)
              else setLineDrafts((old) => ({ ...old, [draftKey(inspectLineId)]: fields }))
            }}
            onSaveLine={async (patch) => { await saveInlineLine(patch) }}
            onAssignVoice={assignVoiceQuick}
            onRerecordLine={rerecordLine}
            onPromoteTake={promoteTake}
            onReplaceShotImage={replaceShotImage}
            onGenerateShotVisual={generateShotVisual}
            onOpenExpert={(studio) => { if (canLeave()) onSwitchExpert(studio) }}
            onClose={() => {
              setInspectLineId('')
              setInspectShotId('')
            }}
          />
        )}

        {showAssistant && (
          <CreatorAssistant
            home={home}
            workspace={workspace}
            chapterId={chapterId}
            segmentId={activeSceneId}
            undoableTaskId={guide?.undoable_task_id || ''}
            sceneTitle={activeSegment?.title || ''}
            tasks={tasks}
            onStartTask={onStartTask}
            onWorkspaceUpdated={(next) => {
              onWorkspaceUpdated(next)
              void loadGuide()
            }}
            onSaveBeforeApply={onSaveWorkspace}
            onOpenAgentSettings={onOpenAgentSettings}
            onNotice={onNotice}
            onClose={() => setShowAssistant(false)}
          />
        )}
      </div>

      {showProgress && <Modal title="Tiến độ làm phim" close={() => setShowProgress(false)}>
        {activeRun && <p>{activeRun.stage_label} · {activeRun.saved_summary}</p>}
        {tasks.filter((t) => t.params.chapter_id === chapterId).map((t) =>
          <p key={t.id}>{t.message} · {t.progress}%</p>)}
      </Modal>}
      {updateSheet && <Modal title="Cập nhật phần đã sửa" close={() => setUpdateSheet(null)}>
        <p>{updateSheet.update_preview.summary}</p>
        {updateSheet.update_preview.first_blocked_scene_id &&
          <p>Cảnh cần xem hình trước tiên: <strong>{updateSheet.update_preview.first_blocked_scene_title}</strong></p>}
        {updateSheet.update_preview.missing_visuals > 0 &&
          <p>Nếu giữ hình hiện có, phim sẽ chờ bạn bổ sung các khung còn thiếu trước khi xuất.</p>}
        <div className="cr-update-options">
          <button className="cr-btn cr-btn-primary" disabled={runBusy}
            onClick={() => void startGuidedRun('update_changed', false)}>Cập nhật lời đọc &amp; bản phim (giữ hình hiện có)</button>
          {updateSheet.update_preview.first_blocked_scene_id && <button className="cr-btn cr-btn-subtle"
            onClick={() => inspectBlockedShot(updateSheet)}>Đi tới cảnh cần đổi hình</button>}
          <button className="cr-btn cr-btn-subtle" disabled={runBusy}
            onClick={() => void startGuidedRun('update_changed', true)}>Cập nhật cả lời đọc và hình ảnh</button>
        </div>
      </Modal>}
      {showFilmSettings && (
        <FilmSettingsModal
          workspace={workspace}
          chapterId={chapterId}
          initialAspect={aspectRatio}
          onSaveBeforeApply={onSaveWorkspace}
          onUpdated={(nextW, nextG) => {
            onWorkspaceUpdated(nextW)
            setGuide(nextG)
          }}
          onNotice={onNotice}
          onClose={() => setShowFilmSettings(false)}
        />
      )}
      {showVoices && (
        <VoicesModal
          home={home}
          workspace={workspace}
          chapterId={chapterId}
          speakers={speakers}
          tasks={tasks}
          onStartTask={onStartTask}
          onSaveBeforeApply={onSaveWorkspace}
          onUpdated={(nextW, nextG) => {
            onWorkspaceUpdated(nextW)
            setGuide(nextG)
          }}
          onNotice={onNotice}
          onClose={() => setShowVoices(false)}
        />
      )}
      {showSoundtrack && (
        <SoundtrackModal
          workspace={workspace}
          chapterId={chapterId}
          onSaveBeforeApply={onSaveWorkspace}
          onUpdated={(nextW, nextG) => {
            onWorkspaceUpdated(nextW)
            setGuide(nextG)
          }}
          onNotice={onNotice}
          onClose={() => setShowSoundtrack(false)}
        />
      )}
      {showVersions && (
        <FriendlyVersions
          chapterId={chapterId}
          revision={workspace.revision}
          onBeforeRestore={canLeave}
          onRestored={(nextW, nextG) => {
            onWorkspaceUpdated(nextW)
            guideRequest.current++
            onChangeChapter(nextG.chapter_id)
            onChangeSegment(nextW.content.chapters[nextG.chapter_id]?.segments[0]?.id || '')
            setActiveRun(nextG.active_run)
            setInspectLineId('')
            setInspectShotId('')
            setSelectedShotId('')
            setEditingLineId('')
            audioRef.current?.pause()
            setPlayingLineId('')
            setShowAssistant(false)
            setLineDrafts({})
            setRecordings({})
            setGuide(nextG)
          }}
          onClose={() => setShowVersions(false)}
          onNotice={onNotice}
        />
      )}
    </div>
  )
}
