/** R165 already resolves XInput profiles and checks foreground ownership.
 * Keep navigation local to this WebView, with the foremost dialog owning focus.
 */
export function installController(){
  function deliver(event:Event){
    const [symbol,state]=(event as CustomEvent<[string,number]>).detail
    const modal=document.querySelector<HTMLDialogElement>('dialog[open]')
    const root=modal??document.querySelector<HTMLElement>('.v5-drawer')??document.body
    const focusable=Array.from(root.querySelectorAll<HTMLElement>('button:not([disabled]),input:not([disabled]),textarea,select:not([disabled]),summary,[tabindex="0"]')).filter(x=>x.getClientRects().length)
    const current=document.activeElement as HTMLElement|null
    const active=current&&root.contains(current)?current:null
    const key=symbol==='Return'?'Enter':['Up','Down','Left','Right'].includes(symbol)?'Arrow'+symbol:symbol
    const move=(delta:number)=>{
      if(!focusable.length)return
      const i=active?focusable.indexOf(active):-1
      const next=focusable[i<0?(delta<0?focusable.length-1:0):(i+delta+focusable.length)%focusable.length]
      next.focus({preventScroll:true})
      next.scrollIntoView({block:'nearest'})
    }
    if(key==='NextFocus'||key==='PreviousFocus'){move(key==='NextFocus'?1:-1);return}
    if(key==='Escape'&&modal){
      const request=new Event('cancel',{cancelable:true})
      if(modal.dispatchEvent(request)&&modal.open&&!modal.matches('.v5-search'))modal.close()
      return
    }
    if(key==='Enter'&&!state&&active?.matches('button,summary,[role=button]')){active.click();return}
    if(key.startsWith('Arrow')){
      const step=['ArrowRight','ArrowDown'].includes(key)?1:-1
      if(active instanceof HTMLSelectElement){
        const next=Math.max(0,Math.min(active.length-1,active.selectedIndex+step))
        if(next!==active.selectedIndex){active.selectedIndex=next;active.dispatchEvent(new Event('change',{bubbles:true}))}
        return
      }
      if(active instanceof HTMLInputElement&&active.type==='range'){
        const increase=key==='ArrowRight'||key==='ArrowUp'
        if(increase)active.stepUp()
        else active.stepDown()
        active.dispatchEvent(new Event('input',{bubbles:true}))
        return
      }
      if(!active?.closest('canvas,.cw-live-table,.v5-search')){move(step);return}
    }
    const target=active??root
    target.dispatchEvent(new KeyboardEvent('keydown',{key,ctrlKey:state===4,shiftKey:state===1,bubbles:true,cancelable:true}))
  }
  window.addEventListener('crownwatch-pad',deliver)
  return ()=>window.removeEventListener('crownwatch-pad',deliver)
}
