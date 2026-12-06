import { onBeforeUnmount, ref, type Ref } from 'vue'

export function useSplitPane(
  root: Ref<HTMLElement | null>,
  axis: 'horizontal' | 'vertical',
  limits: { min: number; max: number; initial: number },
  storageKey: string,
) {
  const constrain = (n: number) => Math.round(Math.min(limits.max, Math.max(limits.min, n)) * 10) / 10
  function restored(): number {
    try {
      const raw = window.localStorage.getItem(storageKey)
      if (raw?.trim() && Number.isFinite(Number(raw))) return constrain(Number(raw))
    } catch { /* Storage is optional. */ }
    return limits.initial
  }
  const value = ref(restored())
  const dragging = ref(false)
  let gesture: { handle: HTMLElement; id: number; start: number; value: number; span: number } | undefined
  function persist() {
    try { window.localStorage.setItem(storageKey, String(value.value)) } catch { /* Storage is optional. */ }
  }
  const offset = (event: PointerEvent) => axis === 'horizontal' ? event.clientX : event.clientY
  function begin(event: PointerEvent) {
    if (event.button !== 0 || gesture || !root.value) return
    const rect = root.value.getBoundingClientRect()
    const span = axis === 'horizontal' ? rect.width : rect.height
    if (!span) return
    const handle = event.currentTarget as HTMLElement
    event.preventDefault()
    gesture = { handle, id: event.pointerId, start: offset(event), value: value.value, span }
    dragging.value = true
    handle.focus({ preventScroll: true })
    try { handle.setPointerCapture(event.pointerId) } catch { /* Window handlers still track it. */ }
    window.addEventListener('pointermove', move, true)
    window.addEventListener('pointerup', finish, true)
    window.addEventListener('pointercancel', cancel, true)
    window.addEventListener('blur', abort)
  }
  function end(event?: PointerEvent, cancelled = false) {
    if (!gesture || (event && event.pointerId !== gesture.id)) return
    const completed = gesture
    gesture = undefined
    dragging.value = false
    if (cancelled) value.value = completed.value
    else persist()
    window.removeEventListener('pointermove', move, true)
    window.removeEventListener('pointerup', finish, true)
    window.removeEventListener('pointercancel', cancel, true)
    window.removeEventListener('blur', abort)
    if (completed.handle.hasPointerCapture?.(completed.id)) completed.handle.releasePointerCapture(completed.id)
  }
  function move(event: PointerEvent) {
    if (gesture && event.pointerId === gesture.id) {
      value.value = constrain(gesture.value + (offset(event) - gesture.start) * 100 / gesture.span)
    }
  }
  function finish(event: PointerEvent) { end(event) }
  function cancel(event: PointerEvent) { end(event, true) }
  function abort() { end(undefined, true) }
  function keydown(event: KeyboardEvent) {
    if (event.key === 'Escape' && gesture) {
      event.preventDefault()
      end(undefined, true)
      return
    }
    let next: number
    const increment = event.shiftKey ? 10 : 2
    if (event.key === (axis === 'horizontal' ? 'ArrowLeft' : 'ArrowUp')) next = value.value - increment
    else if (event.key === (axis === 'horizontal' ? 'ArrowRight' : 'ArrowDown')) next = value.value + increment
    else if (event.key === 'Home') next = limits.min
    else if (event.key === 'End') next = limits.max
    else return
    event.preventDefault()
    value.value = constrain(next)
    persist()
  }
  onBeforeUnmount(() => end(undefined, true))
  const handlers = {
    pointerdown: begin,
    dblclick: () => { value.value = limits.initial; persist() },
    keydown,
  }
  return { value, dragging, handlers }
}
