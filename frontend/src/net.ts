import {useCallback,useEffect,useRef,useState} from 'react'
import type {Cmd,More,Result,Snapshot} from './types'

export const nonce=()=>Array.from(crypto.getRandomValues(new Uint8Array(14)),n=>n.toString(16).padStart(2,'0')).join('')
const sid='ordiva.session'
const device=localStorage.getItem('ordiva.device')||nonce()
localStorage.setItem('ordiva.device',device)
let token=localStorage.getItem(sid)||''
let bootstrap=new URLSearchParams(location.hash.slice(1)).get('host')
if(bootstrap)history.replaceState({},'',location.pathname)
const pendingKey=()=>sid+'.retry.'+token.slice(0,12)
const remember=(key:string)=>{token=key;if(key)localStorage.setItem(sid,key);else localStorage.removeItem(sid)}
class Rejected extends Error {constructor(public status:number,message:string){super(message)}}
export async function api<T>(path:string,body?:unknown):Promise<T>{
 const resp=await fetch('/api/'+path,{
  method:body===undefined?'GET':'POST',headers:{'Authorization':'Bearer '+token,'Content-Type':'application/json'},
  body:body===undefined?undefined:JSON.stringify(body),signal:AbortSignal.timeout(14000),cache:'no-store'
 })
 const value=await resp.json()
 if(!resp.ok)throw new Rejected(resp.status,value.Message||'连接失效')
 return value as T
}
export function saveFile(data:unknown,name:string){
 const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}))
 const el=document.createElement('a');el.href=url;el.download=name;el.click()
 setTimeout(()=>URL.revokeObjectURL(url),5000)
}
export function useServer(){
 const [state,setState]=useState<Snapshot>()
 const [status,setStatus]=useState<'loading'|'online'|'offline'|'join'|'ended'>('loading')
 const [feedback,setFeedback]=useState<Result>()
 const [working,setWorking]=useState(false)
 const [connection,setConnection]=useState(0)
 const [pending,setPending]=useState(!!sessionStorage.getItem(pendingKey()))
 const dirty=useRef(0),busy=useRef(false)
 const change=useCallback(()=>setConnection(n=>n+1),[])
 const join=useCallback(async(code:string)=>{
  try{
   const result=await api<{Key:string}>('join',{Code:code,Device:device})
   remember(result.Key);setStatus('loading');setPending(!!sessionStorage.getItem(pendingKey()));setFeedback(undefined);change()
  }catch(e){setFeedback({OK:false,Message:e instanceof Rejected?e.message:'无法连接主机，请检查局域网地址'});setStatus('join')}
 },[change])
 const refresh=useCallback(async()=>{
  const n=++dirty.current
  try{
   const data=await api<Snapshot>('state')
   if(n!==dirty.current)return
   setState(data);setStatus('online')
  }catch(e){
   if(n!==dirty.current)return
   if(e instanceof Rejected&&e.status===401){setState(undefined);remember('');setStatus('join');return}
   setStatus('offline')
  }
 },[])
 useEffect(()=>{
  if(bootstrap){const code=bootstrap;bootstrap=null;void join(code);return}
  if(!token){setStatus('join');return}
  let disposed=false;let socket:WebSocket|undefined;let timer=0
  const subscribe=()=>{
   if(disposed||!token)return
   socket=new WebSocket((location.protocol==='https:'?'wss':'ws')+'://'+location.host+'/api/stream')
   socket.onopen=()=>{if(socket?.readyState===1)socket.send(token)}
   socket.onmessage=e=>{
    if(disposed)return
    if(e.data==='end'){remember('');setState(undefined);setStatus('join');return}
    if(e.data==='changed')void refresh()
   }
   socket.onclose=()=>{if(!disposed&&token){setStatus('offline');timer=window.setTimeout(subscribe,1800)}}
  }
  void refresh();subscribe()
  const handshake=window.setInterval(()=>{if(!disposed&&token)void refresh()},12000)
  return ()=>{disposed=true;clearInterval(handshake);clearTimeout(timer);socket?.close()}
 },[join,refresh,connection])
 const submit=useCallback(async(body:{Cmd:Cmd,ID:string,World:string}&More):Promise<Result>=>{
  if(busy.current)return {OK:false,Message:'等待上一次请求完成'}
  const key=pendingKey()
  if(sessionStorage.getItem(key)&&JSON.parse(sessionStorage.getItem(key)!).ID!==body.ID){const x={OK:false,Message:'请先核对上次断线的回执'};setFeedback(x);return x}
  busy.current=true;setWorking(true)
  const journal=!['open','create','copy','reset','restore','startLAN','endLAN','renewLAN','viewer'].includes(body.Cmd.Op)
  if(journal)sessionStorage.setItem(key,JSON.stringify(body))
  try{
   const result=await api<Result>('action',body)
   if(journal){sessionStorage.removeItem(key);setPending(false)}
   setFeedback(result)
   await refresh()
   return result
  }catch(e){
   const result={OK:false,Message:e instanceof Rejected?e.message:journal?'回执中断。重新连接后请核对这笔请求。':'连接中断，请核对当前存档和连接状态。'}
   if(journal)setPending(true)
   setFeedback(result);return result
  }finally{busy.current=false;setWorking(false)}
 },[refresh])
 const run=useCallback((c:Cmd,more?:More)=>submit({ID:nonce(),World:state?.Game.ID||'',Cmd:c,...more}),[state?.Game.ID,submit])
 const retry=useCallback(()=>{const item=sessionStorage.getItem(pendingKey());if(item)void submit(JSON.parse(item))},[submit])
 const leave=async(stop=false)=>{
  try{
   const res=await api<Result>(stop?'stop':'leave',{})
   if(res.OK){remember('');++dirty.current;setState(undefined);setStatus(stop?'ended':'join')}
  }catch{setFeedback({OK:false,Message:'请检查连接状态'})}
 }
 useEffect(()=>{
  if(!feedback)return
  const n=setTimeout(()=>setFeedback(undefined),feedback.OK?3000:7500)
  return ()=>clearTimeout(n)
 },[feedback])
 return {state,status,working,feedback,setFeedback,join,run,leave,refresh,pending,retry}
}
