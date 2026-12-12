import { useLayoutEffect, useRef } from 'react'

export function usePanelFocus(onClose: () => void) {
  const panel = useRef<HTMLElement>(null)
  const close = useRef(onClose)
  close.current = onClose

  useLayoutEffect(() => {
    const trigger = document.activeElement
    const drawer = panel.current
    const stage = document.querySelector<HTMLElement>('.cr-stage-column')
    const compact = window.matchMedia('(max-width: 1120px)')
    const sync = () => { if (stage) stage.inert = compact.matches }
    panel.current?.focus()
    sync()
    compact.addEventListener('change', sync)
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !document.querySelector('dialog[open]')) {
        e.preventDefault()
        close.current()
      }
    }
    window.addEventListener('keydown', escape)
    return () => {
      compact.removeEventListener('change', sync)
      window.removeEventListener('keydown', escape)
      if (stage) stage.inert = false
      if (trigger instanceof HTMLElement && trigger.isConnected &&
          (drawer?.contains(document.activeElement) || document.activeElement === document.body)) {
        trigger.focus()
      }
    }
  }, [])
  return panel
}
