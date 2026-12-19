import { useEffect, useRef, useState } from 'react'
import { api } from './api'
import { ApiError, LatestRequest, pendingWrite } from './requestState'
import BusinessEvaluation from './BusinessEvaluation'
import ServiceExperiments from './ServiceExperiments'
import './AgentWorkspace.css'
import './ServiceWorkspace.css'

type Policy = { id: string; slug: string; title: string; text: string; version: number; topic: string; active: boolean; effective_from: string }
type Catalogue = { orders: Record<string, unknown>[]; policies: Policy[]; real_model_configured: boolean; role: string; execution_mode: string }
type RetrievalSettings = { mode: 'lexical' | 'hybrid'; abstention_threshold: number | null; min_index_coverage: number; embedding_revision: string | null }
type Brief = { id: string; title: string; status: string; mode: string }
type RetrievalEvent = { status?: string; duration_ms?: number; kind?: string; name?: string; output?: { retrieval?: string; fallback_reason?: string | null; abstained?: boolean; duration_ms?: number; audit?: { query?: string; requested_mode?: string; effective_mode?: string; candidate_policy_ids?: string[]; candidate_count?: number; evidence_ids?: string[]; top_score?: number | null; threshold?: number | null; index_revision?: string[]; fallback_reason?: string | null } } }
type Task = Brief & { revision: number; conversation_id: string; context: unknown; messages: {sequence: number; text: string; answer: string; status: string}[]; audit: unknown[];
  run: { id: string; status: string; trace: RetrievalEvent[]; error_message?: string; duration_ms: number; token_used: number; result: {draft?: {title: string; summary: string}; evidence?: {id: string; title: string; text: string; source: string}[]} };
  ticket: { id: string; status: string; note: string; revision: number } | null }
const labels: Record<string, string> = { pending: '排队中', running: '执行中', awaiting_input: '等待补充', needs_information: '等待补充', completed: '已回答', awaiting_confirmation: '待审核', confirmed: '已建工单', rejected: '已拒绝', cancelled: '已取消', failed: '执行失败', open: '待处理', in_progress: '处理中', resolved: '已解决' }
const csvExample = 'id,status,amount,days_since_delivery,used,overdue\nA201,delivered,199,3,false,\nA202,shipping,89,,,true'

export default function ServiceWorkspace() {
  const [tab, setTab] = useState('tasks')
  const [items, setItems] = useState<Brief[]>([])
  const [task, setTask] = useState<Task | null>(null)
  const [catalogue, setCatalogue] = useState<Catalogue | null>(null)
  const [retrievalSettings, setRetrievalSettings] = useState<RetrievalSettings | null>(null)
  const [text, setText] = useState('我要申请退款')
  const [reply, setReply] = useState('')
  const [mode, setMode] = useState('mock')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [title, setTitle] = useState('')
  const [summary, setSummary] = useState('')
  const [note, setNote] = useState('')
  const [csv, setCSV] = useState(csvExample)
  const [slug, setSlug] = useState('refund')
  const [policyTitle, setPolicyTitle] = useState('退款规则')
  const [body, setBody] = useState('')
  const [topic, setTopic] = useState('refund')
  const [effective, setEffective] = useState('')
  const selected = useRef('')
  const requests = useRef(new LatestRequest())
  const [receipt, setReceipt] = useState('')
  const sendOnce = async (signature: string, body: object, taskId?: string) => {
    setReceipt('')
    const pending = await pendingWrite(sessionStorage, await api('/auth/me'), signature)
    const path = '/service/tasks' + (taskId ? '/' + taskId + '/messages' : '')
    let id: string
    try {
      const result = await api(path, { method:'POST', body:JSON.stringify({...body, request_key:pending.key}) })
      id = result.id
    } catch (error) {
      if (error instanceof ApiError && [400,401,403,404,409,422].includes(error.status)) throw error
      const check = await api('/service/receipts/' + encodeURIComponent(pending.key) +
        (taskId ? '?task_id=' + encodeURIComponent(taskId) : '')).catch(() => null)
      if (!check?.task_id) throw new Error('提交结果暂时未知。请先同步记录，同一标签页内重试原请求会复用请求编号。')
      id = check.task_id
      setReceipt('响应中断，已核实提交成功并恢复会话。')
    }
    pending.finish()
    if (taskId) setReply('')
    await refresh(id)
  }
  const [syncError, setSyncError] = useState('')
  const [conflict, setConflict] = useState<{id:string; title:string; summary:string} | null>(null)
  const refresh = (id = selected.current, replace = true, reloadCatalogue = false) => requests.current.run(async signal => {
    const rows: Brief[] = await api('/service/tasks', {signal})
    let target: string | undefined = id || rows[0]?.id
    let value: Task | null = null
    if (target) {
      try { value = await api('/service/tasks/' + encodeURIComponent(target), {signal}) }
      catch (error) {
        if (!(error instanceof ApiError) || error.status !== 404) throw error
        target = rows.find(row => row.id !== target)?.id
        if (target) value = await api('/service/tasks/' + encodeURIComponent(target), {signal})
      }
    }
    const config = reloadCatalogue ? await Promise.all([
      api('/service/catalogue', {signal}), api('/service/retrieval/settings', {signal}),
    ]) : null
    return {rows, target, value, config}
  }, ({rows, target, value, config}) => {
    if (selected.current !== target) { setReply(''); setConflict(null) }
    setItems(rows); selected.current = target ?? ''; setTask(value); setSyncError('')
    if (target) localStorage.setItem('service_selected_task', target)
    else localStorage.removeItem('service_selected_task')
    if (config) { setCatalogue(config[0]); setRetrievalSettings(config[1]) }
  }, replace)
  const reload = () => refresh(selected.current || localStorage.getItem('service_selected_task') || '', true, true)
  const syncFailed = () => setSyncError('同步中断，请重试。')
  useEffect(() => {
    const controller = requests.current
    void reload().catch(syncFailed)
    return () => controller.cancel()
  }, [])
  const active = items.some(i => ['running', 'pending'].includes(i.status)) || !!task && ['running', 'pending'].includes(task.status)
  useEffect(() => { if (!active) return; const timer = setInterval(() => void refresh(selected.current, false).catch(syncFailed), 1500); return () => clearInterval(timer) }, [active])
  useEffect(() => { setTitle(task?.run.result.draft?.title ?? ''); setSummary(task?.run.result.draft?.summary ?? ''); setNote(task?.ticket?.note ?? '') }, [task?.id, task?.revision, task?.ticket?.revision, task?.status, task?.run.result.draft?.title, task?.run.result.draft?.summary, task?.ticket?.note])
  const perform = async (job: () => Promise<void>) => { setBusy(true); setError(''); try { await job() } catch (e) { setError(String(e)); await refresh().catch(syncFailed) } finally { setBusy(false) } }
  const taskAction = (action: string, payload: object = {}, method = 'POST') => perform(async () => {
    if (!task) return
    try {
      await api('/service/tasks/' + task.id + '/' + action, {method, body: JSON.stringify({revision: task.revision, ...payload})})
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 409 && action === 'draft') {
        setConflict({id:task.id, title, summary})
        throw new Error('草稿已变化，请对照最新版本和本地修改。')
      }
      throw failure
    }
    setConflict(null)
    await refresh(task.id)
  })
  const isStaff = catalogue && ['admin', 'staff'].includes(catalogue.role)
  const canReply = task && !['running', 'pending', 'confirmed', 'cancelled'].includes(task.status)
  const retrievalEvents = task?.run.trace.filter(event => event.kind === 'tool' && event.name === 'search_policy' && event.output) ?? []
  return <div className="agent-workspace service-workspace">
    <div className="agent-intro"><div><h2>企业售后工作台</h2><p>补充资料、核对政策、审核草稿，在同一会话里完成工单处理。</p></div><span className="service-chip">{catalogue?.execution_mode === 'celery' ? '独立 Worker' : '本地执行'}</span></div>
    <nav className="service-tabs" aria-label="售后工作区">{[['tasks','会话与工单'],['catalogue','订单与政策'],['evaluation','评测与复核']].map(([id,label]) => <button key={id} aria-pressed={tab === id} onClick={() => setTab(id)}>{label}</button>)}</nav>
    {receipt && <p className="agent-notice" role="status">{receipt}</p>}
    {syncError && <div role="alert">{syncError}<button onClick={() => void reload().catch(syncFailed)}>重新同步</button></div>}
    {task && conflict?.id === task.id && <section className="agent-card"><h4>本地未保存的修改</h4><p>{conflict.title}</p><p>{conflict.summary}</p>
      {task.status === 'awaiting_confirmation' && <button onClick={() => {setTitle(conflict.title); setSummary(conflict.summary); setConflict(null); setError('')}}>恢复到编辑框</button>}
      <button onClick={() => {setConflict(null); setError('')}}>放弃本地修改</button></section>}
    {error && <p className="agent-error" role="alert">{error}</p>}
    {catalogue?.orders.length === 0 && <div className="agent-banner">当前租户还没有业务数据。{isStaff && <button disabled={busy} onClick={() => void perform(async () => { await api('/service/catalogue/seed', {method:'POST'}); await reload() })}>加载明确标注的演示数据</button>}也可以在「订单与政策」导入自己的测试资料。</div>}
    {tab === 'tasks' && <>
      <div className="agent-grid"><section className="agent-card"><h3>发起新任务</h3><form onSubmit={e => {e.preventDefault(); void perform(async () => {
        const signature = 'start:' + mode + ':' + text
        await sendOnce(signature, {text, mode})
      })}}><label>任务描述<textarea required maxLength={4000} rows={3} value={text} onChange={e => setText(e.target.value)} /></label><label>执行方式<select value={mode} onChange={e => setMode(e.target.value)}><option value="mock">Mock · 流程验证</option><option value="openai" disabled={!catalogue?.real_model_configured}>真实模型{!catalogue?.real_model_configured && '（未配置）'}</option></select></label><button className="primary" disabled={busy}>新建会话</button></form><p className="service-muted">Mock 汇集订单事实与政策原文，不作模型能力证明。工单保存在本平台。</p></section>
      <section className="agent-card"><h3>最近任务</h3><div className="agent-run-list">{items.map(item => <button key={item.id} disabled={busy} className={task?.id === item.id ? 'selected' : ''} onClick={() => void perform(() => refresh(item.id))}><span>{item.title}</span><small>{labels[item.status] ?? item.status} · {item.mode}</small></button>)}</div></section></div>
      {task && <section className="agent-card"><h3>{task.title} <span className="service-chip">{labels[task.status]}</span></h3><p className="service-muted">会话 {task.conversation_id.slice(0,8)} · 任务版本 {task.revision}</p>
        <div className="service-messages">{task.messages.map(message => <article key={message.sequence}><p className="service-user"><b>你</b><br/>{message.text}</p><p className="service-assistant"><b>Agent</b><br/>{message.answer || labels[message.status]}</p></article>)}</div>
        {task.run.error_message && <p className="agent-error">{task.run.error_message}</p>}
        {canReply && <form onSubmit={e => {e.preventDefault(); void perform(async () => {
          const signature = 'reply:' + task.id + ':' + task.revision + ':' + reply
          await sendOnce(signature, {text:reply, revision:task.revision}, task.id)
        })}}><label>继续补充信息<input required maxLength={4000} placeholder="例如：A102；或请生成工单，注明商品问题" value={reply} onChange={e => setReply(e.target.value)} /></label><button disabled={busy} className="primary">发送并继续处理</button><p className="service-muted">发送新消息会替代尚未确认的旧草稿，重新核对数据。</p></form>}
        {task.status === 'awaiting_confirmation' && task.run.result.draft && <div className="agent-draft"><h4>人工审核</h4><label>工单标题<input value={title} maxLength={150} onChange={e => setTitle(e.target.value)} disabled={!isStaff}/></label><label>处理说明<textarea rows={4} value={summary} maxLength={2000} onChange={e => setSummary(e.target.value)} disabled={!isStaff}/></label>
          {isStaff && <><button disabled={busy || title.trim().length < 3 || summary.trim().length < 3} onClick={() => void taskAction('draft', {title,summary}, 'PATCH')}>保存草稿修改</button><button className="primary" disabled={busy || !!conflict || title !== task.run.result.draft.title || summary !== task.run.result.draft.summary} onClick={() => void taskAction('confirm')}>确认并创建工单</button><button disabled={busy} onClick={() => void taskAction('reject')}>拒绝草稿</button></>}
          <p className="service-muted">修改后先保存。确认时再次校验订单与政策版本；依据已变化时需补充消息重新处理。</p></div>}
        {task.ticket && <div className="agent-draft"><h4>工单 {task.ticket.id.slice(0,8)} · {labels[task.ticket.status]}</h4><label>处理记录<textarea rows={2} maxLength={2000} value={note} onChange={e => setNote(e.target.value)} disabled={!isStaff}/></label>{isStaff && ['in_progress','resolved'].map(status => <button key={status} disabled={busy || status === 'resolved' && !note.trim()} onClick={() => void taskAction('ticket', {revision:task.ticket!.revision,status,note}, 'PATCH')}>{status === 'resolved' ? '记录解决结果' : '标记处理中'}</button>)}</div>}
        {task.status === 'failed' && <button disabled={busy} onClick={() => void taskAction('resume')}>从检查点重试</button>}
        {!['confirmed','cancelled'].includes(task.status) && <button disabled={busy} onClick={() => void taskAction('cancel')}>取消任务</button>}
        <section className="service-retrieval-status"><h4>执行进度 · {task.mode === 'mock' ? 'Mock 演示' : '真实模型'}</h4>
          <ol>{task.run.trace.map((event, index) => <li key={index}>
            {event.kind === 'model' ? '模型决策' : event.kind === 'tool' ? ({search_policy:'检索政策', get_order:'查询订单', draft_ticket:'生成工单草稿'} as Record<string,string>)[event.name ?? ''] ?? event.name : '执行事件'}
            {' · '}{event.status === 'success' ? '完成' : event.status === 'failed' ? '失败' : event.status ?? '已记录'}
            {event.duration_ms != null && ' · ' + event.duration_ms + ' ms'}
          </li>)}</ol><p aria-live="polite">{labels[task.status] ?? task.status}</p></section>
        <details className="agent-trace"><summary>引用依据（当前运行快照）</summary>{task.run.result.evidence?.map(e => <article className="agent-evidence" key={e.id}><b>{e.title}</b><p>{e.text}</p><code>{e.source}</code></article>)}</details>
        {retrievalEvents.length > 0 && <section className="service-retrieval-status"><h4>政策检索状态</h4>{retrievalEvents.map((event, index) => <article key={index}><p><b>{event.output?.retrieval === 'hybrid' ? 'Hybrid' : event.output?.retrieval === 'lexical_fallback' ? '词法回退' : '词法'}</b>{event.output?.abstained ? ' · 已拒答' : ''}{event.output?.fallback_reason ? ` · 原因：${event.output.fallback_reason}` : ''}{event.output?.duration_ms != null ? ` · ${event.output.duration_ms} ms` : ''}</p>{event.output?.audit && <p className="service-muted">查询：{event.output.audit.query} · 候选 {event.output.audit.candidate_count ?? 0} 条 · 命中 {event.output.audit.evidence_ids?.join('、') || '无'} · Top 分数 {event.output.audit.top_score ?? '无'} · 阈值 {event.output.audit.threshold ?? '关闭'} · 索引 {event.output.audit.index_revision?.join(', ') || '无'} · 请求 {event.output.audit.requested_mode} / 生效 {event.output.audit.effective_mode}</p>}</article>)}</section>}
        <details className="agent-trace"><summary>执行轨迹 · {task.run.duration_ms} ms · {task.run.token_used} 已记录 tokens</summary><pre>{JSON.stringify(task.run.trace,null,2)}</pre></details>
        <details className="agent-trace"><summary>审核与操作记录</summary><pre>{JSON.stringify(task.audit,null,2)}</pre></details>
      </section>}
    </>}
    {tab === 'catalogue' && <>
      <div className="agent-grid"><section className="agent-card"><h3>订单 CSV 导入</h3><p>订单号采用 A 加三位数字；相同订单号更新当前租户的记录。</p><label>选择 CSV 文件<input type="file" accept=".csv,text/csv" disabled={!isStaff} onChange={e => {const file=e.target.files?.[0]; if(file) void perform(async () => {if(file.size>300000)throw new Error('文件超过300 KB');setCSV(await file.text())});e.target.value=''}}/></label><label>CSV 内容<textarea rows={7} value={csv} onChange={e => setCSV(e.target.value)} disabled={!isStaff}/></label><button disabled={busy || !isStaff} onClick={() => void perform(async () => {await api('/service/orders/import',{method:'POST',body:JSON.stringify({text:csv})});await reload()})}>校验并导入</button><details><summary>当前订单 {catalogue?.orders.length ?? 0} 条</summary><pre>{JSON.stringify(catalogue?.orders,null,2)}</pre></details></section>
      <section className="agent-card"><h3>发布政策版本</h3><form onSubmit={e => {e.preventDefault();void perform(async () => {await api('/service/policies',{method:'POST',body:JSON.stringify({slug,title:policyTitle,text:body,topic,order_status:topic==='refund'?'delivered':'shipping',effective_from:effective?new Date(effective).toISOString():null})});await reload()})}}>
        <label>文档标识<input required pattern="[a-z][a-z0-9-]{1,79}" value={slug} onChange={e => setSlug(e.target.value)} disabled={!isStaff}/></label><label>标题<input required minLength={2} maxLength={150} value={policyTitle} onChange={e => setPolicyTitle(e.target.value)} disabled={!isStaff}/></label><label>适用范围<select value={topic} onChange={e => setTopic(e.target.value)} disabled={!isStaff}><option value="refund">退款 · 已签收订单</option><option value="delivery">配送 · 运输中订单</option></select></label><label>生效时间（留空立即生效）<input type="datetime-local" value={effective} onChange={e=>setEffective(e.target.value)} disabled={!isStaff}/></label>
        <label>导入 Markdown / TXT<input type="file" accept=".md,.txt,text/plain" disabled={!isStaff} onChange={e => {const file=e.target.files?.[0];if(file)void perform(async()=>{if(file.size>90000)throw new Error('文件过大');setBody(await file.text())});e.target.value=''}}/></label><label>政策正文<textarea required minLength={10} maxLength={30000} rows={6} value={body} onChange={e => setBody(e.target.value)} disabled={!isStaff}/></label><button className="primary" disabled={busy || !isStaff}>发布新版本</button></form></section></div>
      <section className="agent-card"><h3>检索策略</h3>{retrievalSettings && <form onSubmit={e => {e.preventDefault(); const threshold = (e.currentTarget.elements.namedItem('abstention_threshold') as HTMLInputElement).value; void perform(async () => {
        await api('/service/retrieval/settings',{method:'PUT',body:JSON.stringify({mode:retrievalSettings.mode,abstention_threshold:threshold===''?null:Number(threshold)})})
        await reload()
      })}}><label>检索模式<select value={retrievalSettings.mode} disabled={!isStaff} onChange={e=>setRetrievalSettings({...retrievalSettings,mode:e.target.value as RetrievalSettings['mode']})}><option value="lexical">词法（默认）</option><option value="hybrid">Hybrid（需索引就绪）</option></select></label>
        <label>拒答阈值（留空关闭）<input name="abstention_threshold" type="number" min="0" max="1" step="0.01" defaultValue={retrievalSettings.abstention_threshold ?? ''} disabled={!isStaff}/></label>
        <p className="service-muted">索引覆盖要求 {retrievalSettings.min_index_coverage} · Embedding revision {retrievalSettings.embedding_revision ?? '未配置'}。索引缺失或模型未配置时，Hybrid 会记录回退并使用词法检索。</p>
        <button disabled={busy || !isStaff}>保存检索设置</button></form>}</section>
      <section className="agent-card"><h3>政策历史</h3>{catalogue?.policies.map(policy=><article className="agent-evidence" key={policy.id}><b>{policy.title} · {policy.slug} · v{policy.version}</b><p>{policy.active?'未下线':'已下线'} · {new Date(policy.effective_from).toLocaleString()} 生效</p><details><summary>查看原文</summary><pre>{policy.text}</pre></details>{isStaff&&<><button disabled={busy} onClick={()=>{setSlug(policy.slug);setPolicyTitle(policy.title);setBody(policy.text);setTopic(policy.topic);setEffective('')}}>基于此版编辑</button><button disabled={busy||!policy.active} onClick={()=>void perform(async()=>{await api('/service/policies/'+policy.id+'/withdraw',{method:'POST'});await reload()})}>下线此版本</button></>}</article>)}</section>
    </>}
    {tab === 'evaluation' && <><ServiceExperiments/><details className="agent-card"><summary>导入已有离线报告</summary><BusinessEvaluation/></details></>}
  </div>
}
