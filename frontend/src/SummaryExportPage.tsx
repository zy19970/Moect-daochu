import {useEffect,useState} from 'react'
import {Button} from '@/components/ui/button'
import {call} from './native'
import {toast} from '@/components/ui/toast'

type Session = {username:string;display:string;is_group:boolean}
type Props = {scope:string;revision:string;scanBlocked:boolean;busyReason:string;onQueued:()=>void}

export function SummaryExportPage({scope,revision,scanBlocked,busyReason,onQueued}:Props){
  const [blacklist,setBlacklist]=useState<Set<string>|null>(null)
  const [overrides,setOverrides]=useState<Record<string,boolean>>({})
  const [search,setSearch]=useState('')
  const [filter,setFilter]=useState('all')
  const [period,setPeriod]=useState('today')
  const [start,setStart]=useState('')
  const [end,setEnd]=useState('')
  const [saving,setSaving]=useState(false)
  const [submitting,setSubmitting]=useState(false)
  const [error,setError]=useState('')
  const [rangeError,setRangeError]=useState('')
  const [attempt,setAttempt]=useState(0)
  const [rangeResult,setRangeResult]=useState<{key:string;rows:Session[]}|null>(null)
  const validRange=period!=='custom'||(!!start&&!!end&&start<=end)
  const rangeKey=JSON.stringify([scope,revision,period,start,end,attempt,scanBlocked])
  const rangeReady=validRange&&!scanBlocked&&rangeResult?.key===rangeKey
  const sessions=rangeReady?(rangeResult?.rows??[]):[]
  useEffect(()=>{
    let current=true
    setRangeError('')
    if(!validRange||scanBlocked)return ()=>{current=false}
    call('summary_sessions',{scope,period,start,end}).then((rows:Session[])=>{
      if(current)setRangeResult({key:rangeKey,rows})
    }).catch((e:Error)=>{if(current)setRangeError(e.message)})
    return ()=>{current=false}
  },[scope,period,start,end,rangeKey,validRange,scanBlocked])
  useEffect(()=>{
    let current=true
    call('summary_blacklist',{scope}).then((items:string[])=>{
      if(current)setBlacklist(new Set(items))
    }).catch((e:Error)=>{if(current)setError(e.message)})
    return ()=>{current=false}
  },[scope])
  const isBlocked=(id:string)=>blacklist?.has(id)??false
  const selected=(id:string)=>Object.prototype.hasOwnProperty.call(overrides,id)?overrides[id]:!isBlocked(id)
  const chosen=sessions.filter(s=>selected(s.username))
  const visible=sessions.filter(s=>s.display.toLocaleLowerCase().includes(search.toLocaleLowerCase())&&
    (filter==='all'||(filter==='blocked'?isBlocked(s.username):!isBlocked(s.username))))
  const changeBlacklist=async(id:string)=>{
    setSaving(true);setError('')
    try{
      const items=await call('summary_blacklist',{scope,session:id,blocked:!isBlocked(id)})
      setBlacklist(new Set(items))
      setOverrides(old=>{const next={...old};delete next[id];return next})
    }catch(e){setError((e as Error).message)}
    finally{setSaving(false)}
  }
  const submit=async()=>{
    setSubmitting(true);setError('')
    try{
      await call('summary_export',{scope,sessions:chosen.map(s=>s.username),period,start,end})
      toast.info('汇总导出任务已创建')
      onQueued()
    }catch(e){setError((e as Error).message)}
    finally{setSubmitting(false)}
  }
  return <section className="p-4 space-y-4">
    <div>
      <h2 className="text-lg font-semibold">聊天记录汇总导出</h2>
      <p className="text-sm text-muted-foreground">使用当前已刷新快照，手动生成一个 Markdown 文件。所有时间为北京时间（UTC+8）。</p>
    </div>
    <div className="flex flex-wrap items-center gap-2">
      <label htmlFor="summary-period" className="text-sm font-medium">时间范围</label>
      <select id="summary-period" value={period} onChange={e=>setPeriod(e.target.value)} className="rounded-md border border-border bg-background p-2 text-sm">
        <option value="today">今天（00:00 至导出时刻）</option>
        <option value="yesterday">昨天</option><option value="3d">最近3天</option><option value="7d">最近7天</option>
        <option value="custom">自定义时间</option>
      </select>
      {period==='custom'&&<><label className="text-sm">开始 <input aria-label="开始时间" type="datetime-local" value={start} onChange={e=>setStart(e.target.value)} className="border border-border rounded-md bg-background p-1"/></label>
      <label className="text-sm">结束 <input aria-label="结束时间" type="datetime-local" value={end} onChange={e=>setEnd(e.target.value)} className="border border-border rounded-md bg-background p-1"/></label></>}
    </div>
    <div className="flex flex-wrap items-center gap-2">
      <input aria-label="搜索会话" placeholder="搜索群聊或联系人" value={search} onChange={e=>setSearch(e.target.value)} className="flex-1 border border-border bg-background rounded-md p-2 text-sm"/>
      <select aria-label="会话筛选" value={filter} onChange={e=>setFilter(e.target.value)} className="rounded-md border border-border bg-background p-2 text-sm">
        <option value="all">全部</option><option value="normal">普通会话</option><option value="blocked">黑名单</option>
      </select>
      <Button size="sm" variant="outline" disabled={!blacklist||!rangeReady||saving||submitting} onClick={()=>setOverrides({})}>恢复默认选择</Button>
      <Button size="sm" variant="outline" disabled={!blacklist||!rangeReady||saving||submitting} onClick={()=>setOverrides(Object.fromEntries(sessions.map(s=>[s.username,true])))}>全选</Button>
      <Button size="sm" variant="outline" disabled={!blacklist||!rangeReady||saving||submitting} onClick={()=>setOverrides(Object.fromEntries(sessions.map(s=>[s.username,false])))}>取消全选</Button>
    </div>
    {error&&<div className="flex items-center gap-2"><p role="alert" className="text-sm text-red-600 dark:text-red-400">{error}</p><Button size="sm" variant="outline" disabled={saving||submitting} onClick={()=>{setError('');setAttempt(n=>n+1)}}>重新查询会话</Button></div>}
    {busyReason&&<p role="status" className="text-sm text-muted-foreground">{busyReason}</p>}
    {blacklist===null?<p className="text-sm text-muted-foreground">正在读取黑名单设置…</p>:!validRange?<p className="text-sm text-muted-foreground">请选择有效的起止时间。</p>:scanBlocked?<p className="text-sm text-muted-foreground">缓存整理完成后将重新查询会话。</p>:rangeError?<div className="flex items-center gap-2"><p role="alert" className="text-sm text-red-600 dark:text-red-400">{rangeError}</p><Button size="sm" variant="outline" onClick={()=>setAttempt(n=>n+1)}>重新查询</Button></div>:!rangeReady?<p role="status" className="text-sm text-muted-foreground">正在查询该时间范围内有消息的会话…</p>:<>
      <p className="text-sm text-muted-foreground">已选 {chosen.length}/{sessions.length} 个有消息的会话；黑名单默认不选，可临时勾选。本次选择不影响下次。</p>
      <div className="border border-border rounded-lg divide-y divide-border">
        {visible.map(s=><div key={s.username} className="flex items-center gap-3 px-3 py-2">
          <label className="flex flex-1 min-w-0 items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={selected(s.username)} disabled={saving||submitting} onChange={e=>setOverrides(old=>({...old,[s.username]:e.target.checked}))}/>
            <span className="truncate text-sm">{s.display}</span>
            <span className="text-xs text-muted-foreground shrink-0">{s.is_group?'群聊':'个人/其他'}{isBlocked(s.username)?' · 黑名单':''}</span>
          </label>
          <Button size="sm" variant="ghost" disabled={saving||submitting} onClick={()=>void changeBlacklist(s.username)}>{isBlocked(s.username)?'移出黑名单':'加入黑名单'}</Button>
        </div>)}
        {!visible.length&&<p className="p-3 text-sm text-muted-foreground">{sessions.length?'没有匹配的会话。':'该时间范围内没有聊天消息。'}</p>}
      </div>
    </>}
    <div className="sticky bottom-0 bg-card border-t border-border py-3 flex items-center justify-between gap-2">
      <p className="text-xs text-muted-foreground">保留消息及可用引用、转发和附件名称；不导出附件实体、不去重、不自动刷新。</p>
      <Button disabled={!blacklist||!rangeReady||!!busyReason||saving||submitting||!chosen.length} onClick={()=>void submit()}>{submitting?'正在提交…':'汇总导出（'+chosen.length+' 个会话）'}</Button>
    </div>
  </section>
}
