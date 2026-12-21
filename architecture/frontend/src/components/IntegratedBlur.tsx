import { type CSSProperties, useLayoutEffect, useRef } from "react"
import "./integrated.css"

// The main viewport now extends behind the controls. Don't report those hidden
// sections as the visible one to the live panel scheduler.
export function visibleScrollBounds(box: HTMLElement) {
  const rect = box.getBoundingClientRect()
  if (!box.parentElement?.classList.contains("cw-veil-body")) return rect
  const style = getComputedStyle(box)
  return {
    top: rect.top + parseFloat(style.getPropertyValue("--cw-head")),
    bottom: rect.bottom - parseFloat(style.getPropertyValue("--cw-foot")),
  }
}

// Evaluate the approved B masks once. Each pass crosses the same physical bar edge.
const bands = [[.068,7,62],[.134,1,52],[.258,-7,42],[.467,-17,34],[.82,-32,25],[0,-29,52]]
const layers = bands.map(([factor, start, end]) => {
  const stops = Array.from({length:25}, (_,index) => {
    const t = index / 24
    const a = 1 - t**3 * (10 + t * (-15 + 6*t))
    const y = start + t * (end-start)
    return `rgba(0,0,0,${a.toFixed(5)}) calc(var(--bar) ${y<0?'-':'+'} ${Math.abs(y).toFixed(3)}px)`
  })
  const style = {"--curve": stops.join(","), "--factor":factor} as CSSProperties
  return factor ? <i key={factor} style={style}/> : <b key="tint" style={style}/>
})

function Edge({ side }: { side: "top" | "bottom" }) {
  return (
    <div className="cw-veil-edge" data-edge={side}>
      {layers}
    </div>
  )
}

function fade(edge: Element) {
  // Opacity on a wrapper would isolate its descendants from the backdrop.
  const layers = Array.from(edge.children) as HTMLElement[]
  let last = -1
  return (distance: number) => {
    const t = Math.min(1, Math.max(0, distance / 22))
    if (last === t) return
    last = t
    const opacity = String(t * t * (3 - 2 * t))
    for (const layer of layers) layer.style.opacity = opacity
  }
}

function trackColumn(box: HTMLElement, column: HTMLElement) {
  const top = fade(column.firstElementChild!)
  const bottom = fade(column.lastElementChild!)
  let limit = 0
  const scroll = () => {
    const y = box.scrollTop
    top(y)
    bottom(limit - y < 1 ? 0 : limit - y)
  }
  // Tab can focus a button fully inside the native viewport but hidden by
  // a bar. Use the same scroll padding as section jumps, without moving clicks.
  const reveal = (event: FocusEvent) => {
    const node = event.target
    if (!(node instanceof HTMLElement) || !node.matches(":focus-visible")) return
    const rect = node.getBoundingClientRect()
    const bounds = box.getBoundingClientRect()
    const style = getComputedStyle(box)
    if (rect.top < bounds.top + parseFloat(style.scrollPaddingTop) ||
        rect.bottom > bounds.bottom - parseFloat(style.scrollPaddingBottom))
      node.scrollIntoView({ block: "nearest", inline: "nearest" })
  }
  box.addEventListener("scroll", scroll, { passive: true })
  box.addEventListener("focusin", reveal)
  return {
    measure(footGrowth: number) {
      // clientWidth omits the border and the actual native scrollbar gutter.
      const left = box.offsetLeft + box.clientLeft + "px"
      const width = box.clientWidth + "px"
      const extent = Math.max(0, box.scrollHeight - box.clientHeight)
      // A multiline receipt can cover the last row just as a player selects
      // it. Keep a pinned end only for this growth, never for opening a card.
      const pinEnd = footGrowth > 0 && limit > 0 && Math.abs(limit - box.scrollTop) < 1 &&
        Math.abs(extent - limit - footGrowth) < 2
      if (column.style.left !== left) column.style.left = left
      if (column.style.width !== width) column.style.width = width
      limit = extent
      if (pinEnd) box.scrollTop = extent + 1
      scroll()
    },
    dispose() {
      box.removeEventListener("scroll", scroll)
      box.removeEventListener("focusin", reveal)
    },
  }
}

export function IntegratedBlur({ view }: { view: string }) {
  const veil = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const overlay = veil.current!
    const shell = overlay.parentElement!
    const head = shell.querySelector<HTMLElement>(":scope > .cw-shell-header")!
    const foot = shell.querySelector<HTMLElement>(":scope > .cw-veil-foot")!
    const columns = ["aside", "main"].map((tag, index) => {
      const box = shell.querySelector<HTMLElement>(".cw-veil-body > " + tag)!
      const column = overlay.children[index] as HTMLElement
      return { box, ...trackColumn(box, column) }
    })
    // Re-measure on wrapping, tab replacement, expansion, zoom and resize.
    // No layout measurement or React state updates on the scroll path.
    let footHeight = 0
    const resize = new ResizeObserver(entries => {
      let footGrowth = 0
      for (const entry of entries) {
        if (entry.target !== head && entry.target !== foot) continue
        const height = entry.borderBoxSize[0].blockSize
        if (entry.target === foot) {
          footGrowth = height - footHeight
          footHeight = height
        }
        shell.style.setProperty(entry.target === head ? "--cw-head" : "--cw-foot", height + "px")
      }
      for (const column of columns) column.measure(footGrowth)
    })
    resize.observe(head, {box: "border-box"})
    resize.observe(foot, {box: "border-box"})
    for (const { box } of columns) {
      resize.observe(box)
      // The rail has a display:contents wrapper; observe its two flex items.
      for (const child of box.querySelectorAll(":scope > :not(.contents), :scope > .contents > *"))
        resize.observe(child)
    }
    return () => {
      resize.disconnect()
      for (const column of columns) column.dispose()
      shell.style.removeProperty("--cw-head")
      shell.style.removeProperty("--cw-foot")
    }
  }, [view])
  return (
    <div ref={veil} className="cw-veil" aria-hidden="true">
      {["rail", "main"].map(name => (
        <div key={name} className="cw-veil-column" data-region={name}>
          <Edge side="top"/><Edge side="bottom"/>
        </div>
      ))}
    </div>
  )
}
