import {useEffect, useRef, useState} from 'react'
import {ImagePlus, Keyboard, RotateCcw} from 'lucide-react'

type Result = {accepted:boolean; reason?:string; size:number; mime:string; revision:string; ticket:string; chunk:string}
type Bridge = {native_call:(key:string,data:object)=>Promise<Result>}
type Media = {url:string; mime:string}
const eventName='cw-background'
const max=24*1024*1024
const chunkBytes=384*1024
const formats='image/png,image/jpeg,image/gif,image/webp,video/mp4,video/webm'
async function transfer(data:object){
  const api=window.pywebview?.api as unknown as Bridge|undefined
  const reply=await api?.native_call('background',data)
  if(!reply?.accepted)throw Error(reply?.reason||'背景加载失败，请重新选择。')
  return reply
}
function describe(mime:string){
  return mime.startsWith('video/')?'短视频':mime==='image/gif'?'GIF 动图':'图片'
}
function summaryOf(mime:string,size:number){
  const amount=size<1048576?Math.ceil(size/1024)+' KB':(size/1048576).toFixed(1)+' MB'
  return describe(mime)+' · '+amount
}
async function check(file:File){
  if(!file.size||file.size>max)throw Error('请选择 24 MB 以内的非空文件。')
  if(!formats.split(',').includes(file.type))throw Error('支持 JPG、PNG、WebP、GIF、MP4 或 WebM。')
  const video=file.type.startsWith('video/')
  const url=URL.createObjectURL(file)
  const node=video?document.createElement('video'):new Image()
  try{
    await new Promise<void>((resolve,reject)=>{
      const fail=()=>reject(Error('无法播放或打开这个文件，请更换文件或编码格式。'))
      const timer=window.setTimeout(fail,10000)
      const cleanup=()=>window.clearTimeout(timer)
      node.onerror=()=>{cleanup();fail()}
      if(node instanceof HTMLVideoElement){
        node.muted=true
        node.preload='auto'
        node.onloadeddata=()=>{
          cleanup()
          if(!node.videoWidth||!Number.isFinite(node.duration)||node.duration<=0)return fail()
          if(node.duration>60)return reject(Error('视频超过 60 秒，请先截取喜欢的片段。'))
          if(node.videoWidth*node.videoHeight>4096*2160)return reject(Error('请选择 4K 以内的视频。'))
          resolve()
        }
      }else node.onload=()=>{
        cleanup()
        if(node.naturalWidth*node.naturalHeight>24000000)return reject(Error('图片过大，请缩小至 2400 万像素以内。'))
        resolve()
      }
      node.src=url
    })
  }finally{
    node.removeAttribute('src')
    if(node instanceof HTMLVideoElement)node.load()
    URL.revokeObjectURL(url)
  }
}
async function save(file:File){
  await check(file)
  const {ticket}=await transfer({op:'start',size:file.size})
  for(let offset=0;offset<file.size;offset+=chunkBytes){
    const bytes=new Uint8Array(await file.slice(offset,offset+chunkBytes).arrayBuffer())
    let raw=''
    for(let n=0;n<bytes.length;n+=8192)raw+=String.fromCharCode(...bytes.subarray(n,n+8192))
    await transfer({op:'write',ticket,offset,chunk:btoa(raw)})
  }
}

export function useBackground(ready:boolean,notify:(msg:string)=>void){
  const [media,setMedia]=useState<Media|null>(null)
  const report=useRef(notify)
  report.current=notify
  useEffect(()=>{
    if(!ready)return
    let generation=0
    async function load(){
      const job=++generation
      try{
        const {size,mime,revision}=await transfer({op:'info'})
        if(job!==generation)return
        if(!size){setMedia(null);return}
        const parts:BlobPart[]=[]
        for(let offset=0;offset<size;offset+=chunkBytes){
          const {chunk}=await transfer({op:'read',revision,offset})
          if(job!==generation)return
          const raw=atob(chunk)
          if(raw.length!==Math.min(chunkBytes,size-offset))throw Error('背景数据不完整，请重新选择。')
          const bytes=new Uint8Array(raw.length)
          for(let i=0;i<raw.length;i++)bytes[i]=raw.charCodeAt(i)
          parts.push(bytes)
        }
        setMedia({url:URL.createObjectURL(new Blob(parts,{type:mime})),mime})
      }catch(error){if(job===generation)report.current(error instanceof Error?error.message:'无法读取背景。')}
    }
    void load()
    window.addEventListener(eventName,load)
    return ()=>{generation++;window.removeEventListener(eventName,load)}
  },[ready])
  useEffect(()=>()=>{if(media)URL.revokeObjectURL(media.url)},[media])
  return media
}

export function Scene({media,play}:{media:Media;play:boolean}){
  const clip=useRef<HTMLVideoElement>(null)
  const still=useRef<HTMLCanvasElement>(null)
  useEffect(()=>{
    const video=clip.current
    if(!video)return
    const sync=()=>{
      if(document.hidden||!play)video.pause()
      else void video.play().catch(()=>{}) // The poster remains when playback is suspended.
    }
    sync()
    document.addEventListener('visibilitychange',sync)
    return ()=>{document.removeEventListener('visibilitychange',sync);video.pause()}
  },[media,play])
  useEffect(()=>{
    const c=still.current
    if(!c)return
    const image=new Image()
    image.onload=()=>{
      const scale=Math.min(1,1920/image.naturalWidth,1080/image.naturalHeight)
      c.width=Math.round(image.naturalWidth*scale)
      c.height=Math.round(image.naturalHeight*scale)
      c.getContext('2d')?.drawImage(image,0,0,c.width,c.height)
    }
    image.src=media.url
    return ()=>{image.onload=null}
  },[media,play])
  return <div className="cw-personal-scene" aria-hidden>
    {media.mime.startsWith('video/')?<video ref={clip} muted loop playsInline disablePictureInPicture src={media.url}/>:
      play?<img alt="" src={media.url}/>:<canvas ref={still}/>}
  </div>
}

export function PersonalSettings({auto,toggle}:{auto:boolean;toggle:()=>void}){
  const file=useRef<HTMLInputElement>(null)
  const [busy,setBusy]=useState(false)
  const [summary,setSummary]=useState('默认背景')
  const [error,setError]=useState('')
  const [exists,setExists]=useState(false)
  const edited=useRef(false)
  useEffect(()=>{
    let live=true
    transfer({op:'info'}).then(info=>{
      if(live&&!edited.current&&info.size){setExists(true);setSummary(summaryOf(info.mime,info.size))}
    }).catch(()=>{if(live&&!edited.current){setError('背景文件不可用，可恢复默认。');setExists(true)}})
    return ()=>{live=false}
  },[])
  async function select(value?:File){
    edited.current=true
    setBusy(true);setError('')
    try{
      if(value)await save(value)
      else await transfer({op:'reset'})
      setSummary(value?summaryOf(value.type,value.size):'默认背景')
      setExists(!!value)
      window.dispatchEvent(new Event(eventName))
    }catch(err){setError(err instanceof Error?err.message:'更换背景失败，请重试。')}
    finally{setBusy(false)}
  }
  return <>
    <section>
      <h3><ImagePlus size={17}/>主页背景 <small>{busy?'处理中…':summary}</small></h3>
      <p>图片、GIF 动图或 60 秒内的 MP4 / WebM，最大 24 MB。仅保存在本机，视频静音循环。</p>
      <input ref={file} type="file" aria-label="导入背景" accept={formats} hidden disabled={busy}
        onChange={e=>{const chosen=e.currentTarget.files?.[0];e.currentTarget.value='';if(chosen)void select(chosen)}}/>
      <div className="cw-display-modes cw-personal-actions">
        <button className="cw-live-button" disabled={busy} onClick={()=>file.current?.click()}>{exists?'更换背景':'选择文件'}</button>
        <button className="cw-live-button" disabled={busy||!exists} onClick={()=>void select()}><RotateCcw size={14}/>恢复默认</button>
      </div>
      {error&&<p role="alert">{error}</p>}
    </section>
    <section>
      <h3><Keyboard size={17}/>快捷键自动确认转存
        <button type="button" className="cw-live-button" role="switch" aria-label="快捷键自动确认转存" aria-checked={auto}
          onClick={toggle}>{auto?'已开启':'已关闭'}<span className="cw-switch-track"/></button>
      </h3>
      <p>游戏内用 F10 切换国库互通、Ctrl+F10 切换钱袋容量无限，手柄和轮盘同样适用。</p>
      <p>{auto?'超出的金币会自动转入国库。余额或场景变化时停止切换。':'需要转存时，在游戏画面上确认金额。20 秒内未确认会自动取消。'}</p>
    </section>
  </>
}
