import {useLayoutEffect, useRef, useState, type RefObject} from "react"

// A successful native close clears the model immediately. Keep only the last
// rendered view through the exit, with input disabled until focus returns.
export function useDialogPresence<T>(ref:RefObject<HTMLDialogElement|null>, value:T) {
  const last=useRef(value)
  const [,release]=useState(0)
  const visible=!!value
  useLayoutEffect(()=>{if(value)last.current=value},[value])
  useLayoutEffect(()=>{
    const el=ref.current
    if(!el)return
    if(visible){
      if(!el.open)el.showModal()
      return
    }
    if(!el.open)return
    const finish=()=>{
      el.close()
      last.current=value
      release(n=>n+1)
    }
    if(!el.closest('[data-appearance-motion=on]')||matchMedia('(prefers-reduced-motion:reduce)').matches||document.hidden){
      finish()
      return
    }
    el.inert=true
    el.dataset.leaving=''
    const timer=window.setTimeout(finish,165)
    return ()=>{clearTimeout(timer);el.inert=false;delete el.dataset.leaving}
  },[visible,ref])
  return value||last.current
}
