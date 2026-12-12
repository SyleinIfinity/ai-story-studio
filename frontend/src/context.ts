import { createContext, useContext } from 'react'
import type { Workspace, Studio, Home, Task, Chapter, Segment } from './types'
export interface Desk {
  w: Workspace
  home: Home
  mod: Studio
  cid: string
  ch: Chapter
  seg: Segment | undefined
  segmentId: string
  setSegment: (s: string) => void
  edit: (fn: (w: Workspace) => void) => void
  run: (fn: () => Promise<unknown>) => void
  save: () => Promise<Workspace | null>
  setW: (w: Workspace) => void
  notice: (s: string) => void
  dialog: (s: string) => void
  tasks: Task[]
  task: (data: Record<string, unknown>) => Promise<{ id: string }>
  command: (action: string, other?: object) => Promise<any>
  importFile: (kind: 'manuscript' | 'media', opts?: object) => Promise<void>
  selection: string
  setSelection: (v: string) => void
}
export const Context = createContext<Desk | null>(null)
export function useDesk() {
  const d = useContext(Context)
  if (!d) throw Error('Chưa mở dự án.')
  return d
}
