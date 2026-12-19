import { useState } from 'react'
import { api } from './api'

export type Library = { id: string; name: string; documents: { id: string; filename: string; version: string; chunks: number }[] }
type Hit = { id: string; title: string; location: string; text: string }
type Props = {
  libraries: Library[]
  selected: string
  choose: (id: string) => void
  version: string
  setVersion: (v: string) => void
  reload: () => Promise<void>
  useLibrary: () => void
}

export default function FeedbackLibrary({ libraries, selected, choose, version, setVersion, reload, useLibrary }: Props) {
  const [name, setName] = useState('')
  const [file, setFile] = useState<File>()
  const [query, setQuery] = useState('')
  const [hits, setHits] = useState<Hit[]>()
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const library = libraries.find(l => l.id === selected)
  const root = '/agent/libraries'
  const path = root + '/' + selected
  async function perform(action: () => Promise<void>) {
    setBusy(true); setMessage(''); setHits(undefined)
    try { await action() }
    catch (error) { setMessage(String(error)) }
    finally { setBusy(false) }
  }
  function update(url: string, method: string, body?: BodyInit) {
    void perform(async () => {
      const result = await api(url, { method, body })
      await reload()
      if (url === root) choose(result.id)
      if (method === 'DELETE' && url === path) choose('')
      setName('')
      setMessage(result.chunks ? '已收录 ' + result.chunks + ' 个片段' : '已更新知识库')
    })
  }
  const exists = library?.documents.some(d => d.filename === file?.name && d.version === version.trim())
  return <div className="agent-grid library-grid">
    <section className="agent-card">
      <h3>管理知识库</h3>
      <label>当前知识库<select disabled={busy} value={selected} onChange={e => choose(e.target.value)}>
        <option value="">请选择或新建</option>
        {libraries.map(l => <option key={l.id} value={l.id}>{l.name} · {l.id.slice(0,6)}</option>)}
      </select></label>
      <label>知识库名称<input disabled={busy} maxLength={80} value={name} onChange={e => setName(e.target.value)}/></label>
      <div className="agent-tabs">
        <button disabled={busy || !name.trim()} onClick={() => update(root,'POST',JSON.stringify({ name }))}>新建知识库</button>
        {library && <><button disabled={busy || !name.trim()} onClick={() => update(path,'PATCH',JSON.stringify({ name }))}>重命名</button>
        <button disabled={busy} onClick={() => { if (confirm('下线整个知识库？历史运行和原文将保留。')) update(path,'DELETE') }}>下线整库</button></>}
      </div>
      {message && <p role="status">{message}</p>}
      {library && <>
        <h4>上传版本资料</h4>
        <label>游戏版本<input disabled={busy} maxLength={80} value={version} onChange={e => { setVersion(e.target.value); setHits(undefined) }}/></label>
        <label>选择文档<input type="file" disabled={busy} accept=".pdf,.docx,.md,.txt" onChange={e => setFile(e.target.files?.[0])}/></label>
        <p className="agent-muted">PDF、DOCX、UTF-8 Markdown 或 TXT，最多 4 MiB。同版本同名文件将替换旧版。请勿上传敏感资料。</p>
        <button className="primary" disabled={busy || !file || !version.trim()} onClick={() => {
          if (!file || (exists && !confirm('替换同名文档？历史引用会保留。'))) return
          const data = new FormData()
          data.set('file',file); data.set('version',version)
          update(path+'/documents','POST',data)
        }}>{exists ? '替换文档' : '上传并分块'}</button>
      </>}
    </section>
    <section className="agent-card">
      <h3>{library ? library.name + ' · ' + library.documents.length + ' 份资料' : '版本资料'}</h3>
      {!library ? <p>先创建或选择知识库，再上传资料并试查。</p> : <>
        {library.documents.map(d => <div className="agent-history" key={d.id}>
          <span>{d.filename} · {d.version} · {d.chunks} 段</span>
          <button disabled={busy} onClick={() => { if (confirm('下线此文档？历史引用会保留。')) update(path+'/documents/'+d.id,'DELETE') }}>下线</button>
        </div>)}
        <h4>试查版本 {version}</h4>
        <label>检索关键词<input disabled={busy} value={query} maxLength={500} onChange={e => { setQuery(e.target.value); setHits(undefined) }}/></label>
        <div className="agent-tabs">
          <button disabled={busy || !query.trim() || !version.trim()} onClick={() => void perform(async () => {
            setHits(await api(path+'/search',{ method:'POST',body:JSON.stringify({query,version}) }))
          })}>试查原文</button>
          <button className="primary" disabled={busy} onClick={useLibrary}>使用此库分析反馈</button>
        </div>
        {hits?.length === 0 && <p>未命中，请检查版本或更换关键词。</p>}
        {hits?.map(h => <article className="agent-evidence" key={h.id}><b>{h.title} · {h.location}</b><p>{h.text}</p></article>)}
      </>}
    </section>
  </div>
}
