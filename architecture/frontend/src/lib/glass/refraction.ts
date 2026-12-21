// A shared, bounded set of local PNG displacement fields for one glass session.
// No screen capture or per-frame texture generation is involved.
type Lens = 'base' | 'drop'
const ns = 'http://www.w3.org/2000/svg'
const maps = new Map<string, string>()
let clients = 0, serial = 0

function field(w: number, h: number, r: number, kind: Lens, scale: number) {
  const key = [kind, w, h, r].join('/')
  const cached = maps.get(key)
  if (cached) return cached

  // The neutral centre needs no samples. Bound the texture even on 4K screens.
  const fit = Math.min(1, 2048 / Math.max(w, h), Math.sqrt(524288 / (w * h)))
  const canvas = document.createElement('canvas')
  const width = canvas.width = Math.ceil(w * fit)
  const height = canvas.height = Math.ceil(h * fit)
  const ctx = canvas.getContext('2d')!
  const frame = ctx.createImageData(width, height)
  const data = frame.data
  new Uint32Array(data.buffer).fill(0xff008080)
  const drop = kind === 'drop'
  const rim = drop ? Math.min(10, h * .36) : Math.min(16, h * .4, w * .4)
  const power = drop ? rim * .47 : rim * .54
  const band = Math.ceil(rim * width / w) + 1
  const inset = w / 2 - r
  for (let j = 0; j < height; j++) {
    const y = (j + .5) * h / height - h / 2
    const dy = Math.abs(y) - (h / 2 - r)
    for (let i = 0; i < width; i++) {
      if (!drop && i === band && h / 2 - Math.abs(y) > rim && width > 2 * band)
        i = width - band
      const x = (i + .5) * w / width - w / 2
      const dx = Math.abs(x) - inset
      // Signed distance to a rounded box and its outward unit normal.
      const u = Math.max(0, dx), v = Math.max(0, dy)
      const len = Math.sqrt(u * u + v * v)
      const d = len + Math.min(0, Math.max(dx, dy)) - r
      if (!drop && d <= -rim) continue
      const nx = len ? u / len : Number(dx > dy)
      const ny = len ? v / len : Number(dy >= dx)
      const t = Math.max(0, Math.min(1, 1 + d / rim))
      const bend = power * t * t * (3 - 2 * t)
      // Sample toward the optical axis. A held drop magnifies the centre by 4%.
      const k = 4 * (j * width + i)
      data[k]   = 127.5 - (Math.sign(x) * nx * bend + (drop ? .038 * x : 0)) * 255 / scale
      data[k+1] = 127.5 - (Math.sign(y) * ny * bend + (drop ? .038 * y : 0)) * 255 / scale
    }
  }
  ctx.putImageData(frame, 0, 0)
  const url = canvas.toDataURL('image/png')
  if (maps.size >= 16) maps.delete(maps.keys().next().value!)
  maps.set(key, url)
  return url
}

function svg<K extends keyof SVGElementTagNameMap>(name: K, attrs: Record<string,string|number>) {
  const element = document.createElementNS(ns, name)
  for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, String(value))
  return element
}

function opticalFilter(w: number, h: number, radius: number, kind: Lens) {
  const id = 'cw-lens-' + (++serial)
  const root = svg('svg', {width:0, height:0, 'aria-hidden':'true','data-optic':kind})
  const filter = svg('filter', {id, x:0, y:0, width:1, height:1,
    filterUnits:'objectBoundingBox', primitiveUnits:'userSpaceOnUse', 'color-interpolation-filters':'sRGB'})
  const image = svg('feImage', {x:0, y:0, width:w, height:h, preserveAspectRatio:'none', result:'field'})
  filter.append(image)
  const scale = kind === 'base' ? 20 : 12 + Math.max(w,h) * .042
  const uri = field(w, h, radius, kind, scale)
  function displace(s: number, output: string) {
    filter.append(svg('feDisplacementMap', {in:'SourceGraphic', in2:'field', scale:s,
      xChannelSelector:'R', yChannelSelector:'G', result:output}))
  }
  if (kind === 'base') displace(scale, 'lens')
  else {
    // Split only the moving lens. The offset approaches zero at its centre.
    for (let c=0;c<3;c++) {
      displace(scale * (1 + (1-c)*.066), 'lens')
      const matrix = new Array(20).fill(0)
      matrix[c*6] = matrix[18] = 1
      filter.append(svg('feColorMatrix', {in:'lens', type:'matrix', values:matrix.join(' '), result:'c'+c}))
    }
    filter.append(svg('feBlend', {in:'c0', in2:'c1', mode:'screen', result:'rg'}),
                  svg('feBlend', {in:'rg', in2:'c2', mode:'screen'}))
  }
  root.append(filter)
  return {root, image, uri, id}
}

// Install only after the local map has decoded. While resizing, keep the CSS
// frosted layer, debounce the replacement, and discard late image events.
export function mountOptics(target: HTMLElement, kind: Lens) {
  if (!('SVGFEDisplacementMapElement' in window) || !('SVGFEImageElement' in window) ||
      !CSS.supports('backdrop-filter','blur(1px) url("#cw-test")')) return () => {}
  clients++
  let timer = 0, key = ''
  let current: SVGSVGElement | undefined
  const clear = () => {
    clearTimeout(timer)
    target.style.removeProperty('--cw-optic')
    current?.remove()
    current = undefined
  }
  const update = () => {
    const w=target.offsetWidth, h=target.offsetHeight
    const r=Math.min(w/2,h/2,parseFloat(getComputedStyle(target).borderTopLeftRadius)||0)
    const size=[w,h,r].join('/')
    if (key===size) return
    const first=!key
    key=size
    clear()
    if (!w || !h) return
    const create = () => {
      try {
        const {root,image,id,uri}=opticalFilter(w,h,r,kind)
        current=root
        // Some WebView2 versions decode feImage but never fire its load event.
        // Decode this same local URI explicitly before exposing the filter.
        const decoded=new Image()
        image.onerror = () => { if (current===root) clear() }
        document.body.append(root)
        image.setAttribute('href',uri)
        decoded.src=uri
        decoded.decode().then(() => {
          if (current===root && target.isConnected) target.style.setProperty('--cw-optic','url("#'+id+'")')
        }).catch(()=>{ if (current===root) clear() })
      } catch { clear() } // CSS fallback also covers disabled canvas/readback.
    }
    if(first) create()
    else timer=window.setTimeout(create,90)
  }
  const resize = new ResizeObserver(update)
  resize.observe(target)
  update()
  return () => {
    resize.disconnect()
    clear()
    if (!--clients) maps.clear()
  }
}
