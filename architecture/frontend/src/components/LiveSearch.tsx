import {useLayoutEffect,useEffect,useMemo,useRef,useState,type RefObject} from 'react'
import { Search, CornerDownLeft, X } from 'lucide-react'
import { TABS,type TabId } from '@/data/crownwatchData'
import {tr,type UiLang} from '@/data/i18n'
export type Match={tab:TabId;section:string;title:string;widget?:string;command?:string;aliases?:string}
const normalize=(s:string)=>s.normalize('NFKC').trim().toLowerCase()
const synonyms=['钻石 宝石 gems gem','金币 硬币 coins coin','钱袋 钱包 purse wallet','斗蛐蛐 生成单位 arena','速度 倍速 speed','快捷键 热键 hotkeys','城墙 驻军 guards']
export function LiveSearch({items,choose,close,lang,pop}:{pop:RefObject<HTMLDialogElement|null>;items:Match[];choose:(m:Match)=>void;close:()=>void;lang:UiLang}){
 const [query,setQuery]=useState('')
 const [filter,scope]=useState<TabId|null>(null)
 const [cursor,setCursor]=useState(0)
 const input=useRef<HTMLInputElement>(null)
 const list=useRef<HTMLDivElement>(null)
 useLayoutEffect(()=>{
   const previous=document.activeElement
   const el=pop.current
   const results=list.current!
   const jump=(e:Event)=>{
     const i=Array.prototype.indexOf.call(results.children,(e as CustomEvent).detail)
     if(i>=0){setCursor(i);input.current?.focus({preventScroll:true})}
   }
   results.addEventListener('cw-select-match',jump)
   if(el&&!el.open)el.showModal()
   input.current?.focus()
   return ()=>{
     results.removeEventListener('cw-select-match',jump)
     el?.close()
     if(previous instanceof HTMLElement&&previous.isConnected&&!document.querySelector('dialog[open]'))previous.focus({preventScroll:true})
   }
 },[])
 useEffect(()=>list.current?.children[cursor]?.scrollIntoView({block:'nearest'}),[cursor,query,filter])
 const index=useMemo(()=>{
   const unique=new Map<string,Match>()
   for(const m of items){
     const key=m.tab+'/'+m.section+'/'+m.title
     if(!unique.has(key)||m.command)unique.set(key,m)
   }
   return Array.from(unique.values(),m=>{
     const title=normalize(m.title)
     const text=title+' '+normalize(m.aliases??'')
     const related=synonyms.filter(group=>group.split(' ').some(s=>title.includes(s)))
     return {m,title,text,full:text+' '+related.join(' ')}
   })
 },[items])
 const q=normalize(query)
 const hits=useMemo(()=>{
   const terms=q.split(/\s+/)
   return index.filter(x=>terms.every(t=>x.full.includes(t))).sort((a,b)=>
     Number(b.title===q)-Number(a.title===q)||Number(b.title.startsWith(q))-Number(a.title.startsWith(q))||
     Number(b.text.includes(q))-Number(a.text.includes(q))||Number(!!b.m.command)-Number(!!a.m.command)).map(x=>x.m)
 },[q,index])
 const rows=filter?hits.filter(x=>x.tab===filter):hits
 const en=lang==='en'
 const change=(v:string,tab:TabId|null)=>{setQuery(v);scope(tab);setCursor(0);input.current?.focus()}
 const tabTitle=(t:string)=>tr(TABS.find(x=>x.id===t)?.label??t,lang)
 return <dialog ref={pop} aria-label={en?'Find an action':'查找功能'} onCancel={e=>{e.preventDefault();close()}} className="cw-live-dialog v5-search" onClick={e=>{if(e.target===pop.current)close()}}>
   <div className="v5-query"><Search size={18}/><input ref={input} value={query} aria-label={en?'Search':'搜索'} placeholder={en?'Find an action, site or shortcut…':'搜索功能、地标或热键…'}
     role="combobox" aria-controls="cw-hits" aria-expanded="true" aria-activedescendant={rows.length?'cw-hit-'+cursor:undefined}
     onChange={e=>change(e.target.value,filter)}
     onKeyDown={e=>{
       if(e.nativeEvent.isComposing||!rows.length)return
       if(e.key==='Enter'&&!e.shiftKey&&rows[cursor]){e.preventDefault();choose(rows[cursor]);return}
       if(e.key==='ArrowDown'||e.key==='ArrowUp'||e.key==='Enter'){
         e.preventDefault();setCursor((cursor+(e.key==='ArrowDown'?1:-1)+rows.length)%rows.length)
       }
     }}/>
     {query&&<button aria-label={en?'Clear':'清空搜索'} onClick={()=>change('',filter)}><X size={15}/></button>}
     <span>{rows.length?cursor+1:0} / {rows.length}</span><button className="cw-kbd" onClick={close}>Esc</button></div>
   <div className="cw-scope">
     <button aria-pressed={filter===null} onClick={()=>change(query,null)}>{en?'All':'全部'} <small>{hits.length}</small></button>
     {TABS.map(t=>{
       const count=hits.filter(x=>x.tab===t.id).length
       return count||filter===t.id?<button key={t.id} aria-pressed={filter===t.id} onClick={()=>change(query,t.id)}>{tabTitle(t.id)} <small>{count}</small></button>:null
     })}
   </div>
   <div id="cw-hits" data-query={q} role="listbox" ref={list} className="v5-matches cw-scroll">
    {rows.map((row,i)=><button role="option" id={'cw-hit-'+i} tabIndex={-1} key={row.tab+'/'+row.section+'/'+row.title} aria-selected={cursor===i} onClick={()=>choose(row)}>
      <span>{row.title}</span><small>{tabTitle(row.tab)}</small>{i===cursor&&<CornerDownLeft size={14}/>}</button>)}
   </div>
   {!rows.length&&<div className="cw-no-hits">
    <p>{hits.length?(en?'Matches in other tabs':'其他专区有匹配项'):(en?'No matches. Try a shorter term or a shortcut.':'没找到，试试更短的名称或快捷键。')}</p>
    {hits.length?<button onClick={()=>change(query,null)}>{en?'Show all':'查看全部'} · {hits.length}</button>:
     (en?['Speed','HUD','F5']:['倍速','宝石','HUD','建筑']).map(s=><button key={s} onClick={()=>change(s,null)}>{s}</button>)}
   </div>}
   <div className="cw-search-keys"><kbd>↑ ↓</kbd>{en?'Move':'选择'}<kbd>Enter</kbd>{en?'Open':'打开'}<kbd>Esc</kbd>{en?'Close':'关闭'}</div>
 </dialog>
}
