// One transient surface per WebView. Use the top layer inside native dialogs too.
export function installHoverHelp(){
  const bubble=document.createElement('div')
  bubble.className='cw-hover-help'
  bubble.id='cw-hover-help'
  bubble.setAttribute('role','tooltip')
  if('showPopover' in bubble)bubble.setAttribute('popover','manual')
  let target:HTMLElement|null=null
  let original:string|null=null
  let timer=0
  function dismiss(){
    window.clearTimeout(timer)
    if(target){
      if(original && !target.hasAttribute('title'))target.setAttribute('title',original)
      if(target.getAttribute('aria-describedby')===bubble.id)target.removeAttribute('aria-describedby')
    }
    target=null
    original=null
    bubble.remove()
  }
  function show(element:HTMLElement,keyboard:boolean){
    if(target===element)return
    dismiss()
    const text=element.dataset.cwTip||element.title
    if(!text?.trim())return
    original=element.getAttribute('title')
    if(original)element.removeAttribute('title')
    target=element
    timer=window.setTimeout(()=>{
      if(!element.isConnected||document.hidden||element!==target){dismiss();return}
      const box=element.getBoundingClientRect()
      if(!box.width||!box.height){dismiss();return}
      bubble.textContent=text
      bubble.style.visibility='hidden'
      const owned=element.closest('dialog[open]')
      ;(owned||document.body).append(bubble)
      if(bubble.showPopover)bubble.showPopover()
      if(!element.hasAttribute('aria-describedby'))element.setAttribute('aria-describedby',bubble.id)
      const margin=10
      const w=bubble.offsetWidth,h=bubble.offsetHeight
      const x=Math.min(innerWidth-margin-w,Math.max(margin,(box.left+box.right-w)/2))
      const below=box.bottom+8
      const y=below+h<=innerHeight-margin?below:box.top-h-8
      bubble.style.left=Math.max(margin,x)+'px'
      bubble.style.top=Math.max(margin,Math.min(innerHeight-margin-h,y))+'px'
      bubble.style.visibility='visible'
    },keyboard?80:360)
  }
  function enter(e:Event){
    if(e instanceof PointerEvent&&(e.pointerType==='touch'||e.buttons))return
    const el=e.target instanceof Element?e.target.closest<HTMLElement>('[data-cw-tip],[title]'):null
    if(target&&e.target instanceof Node&&target.contains(e.target))return
    if(el && (e.type!=='focusin'||el.matches(':focus-visible')))show(el,e.type==='focusin')
    else dismiss()
  }
  function leave(e:MouseEvent|FocusEvent){
    if(target&&(!(e.relatedTarget instanceof Node)||!target.contains(e.relatedTarget)))dismiss()
  }
  document.addEventListener('pointerover',enter)
  document.addEventListener('pointerout',leave)
  document.addEventListener('focusin',enter)
  document.addEventListener('focusout',leave)
  for(const name of ['pointerdown','keydown','wheel','scroll','visibilitychange'])
    document.addEventListener(name,dismiss,{capture:true,passive:true})
  window.addEventListener('blur',dismiss)
  window.addEventListener('resize',dismiss)
}
