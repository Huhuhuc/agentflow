import { chromium } from 'playwright-core'
import { spawn } from 'node:child_process'
import { mkdtemp, rm } from 'node:fs/promises'

import { join, resolve } from 'node:path'
import { createServer } from 'vite'
import { createServer as socket } from 'node:net'
import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'

const tmp = await mkdtemp(join(resolve('../backend'), 'agentflow-e2e-'))
const port = async () => {
  const s = socket()
  await new Promise(resolve => s.listen(0, '127.0.0.1', resolve))
  const number = s.address().port
  await new Promise(resolve => s.close(resolve))
  return number
}
const python = process.env.E2E_PYTHON || resolve('../backend/.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
const backend = await port()
const web = await port()
assert.notEqual(backend, web)
const base = 'http://127.0.0.1:' + backend
const url = 'http://127.0.0.1:' + web
let server, browser, processError
const child = spawn(python, ['-m','uvicorn','app.main:app','--app-dir',resolve('../backend'),'--host','127.0.0.1','--port',String(backend),'--log-level','warning'], {
  cwd: tmp, windowsHide:true, stdio:'inherit',
  env:{...process.env, DATABASE_URL:'sqlite:///./demo.db',
    DEMO_MODE:'true', JWT_SECRET:randomUUID(), EXECUTION_MODE:'inline', LLM_MODE:'mock',
    RETRIEVAL_MODE:'lexical', OPENAI_API_KEY:'', CORS_ORIGINS:url}
})
child.on('error', err => { processError = err })
try {
  for (let i=0; i<120; i++) {
    if (processError || child.exitCode !== null) throw processError ?? new Error('API stopped')
    if ((await fetch(base+'/health/live').catch(()=>null))?.ok) break
    if (i===119) throw new Error('API startup timeout')
    await new Promise(resolve => setTimeout(resolve,250))
  }
  process.env.VITE_API_URL = base+'/api/v1'
  server = await createServer({server:{host:'127.0.0.1',port:web,strictPort:true},logLevel:'error'})
  await server.listen()
  browser = await chromium.launch({channel:process.env.E2E_CHANNEL || 'chrome', headless:true})
  const page = await browser.newPage()
  page.setDefaultTimeout(12000)
  const click = (p,name) => p.getByRole('button',{name,exact:true}).click()
  const waitStatus = (p,name) => p.locator('p[aria-live="polite"]').filter({hasText:name}).waitFor()
  let catalogueReads = 0
  page.on('request', request => {
    if (request.method() === 'GET' && request.url().endsWith('/service/catalogue')) catalogueReads++
  })
  await page.goto(url)
  await click(page,'加载明确标注的演示数据')
  const create = page.getByRole('button',{name:'新建会话'})
  await create.click({trial:true})
  const initialReads = catalogueReads
  const loseResponse = async route => {
    if (route.request().method() !== 'POST') return route.continue()
    const response = await route.fetch()
    assert.ok(response.ok())
    await route.abort('failed')
  }
  await page.route('**/service/tasks', loseResponse)
  await create.click()
  await page.getByText(/已核实提交成功/).waitFor()
  await page.unroute('**/service/tasks', loseResponse)
  assert.equal(await page.locator('.agent-run-list button').count(), 1)
  await waitStatus(page,'等待补充')
  const reply = async text => {
    await page.getByLabel('继续补充信息').fill(text)
    await click(page,'发送并继续处理')
  }
  await page.route('**/service/tasks/*/messages', loseResponse)
  await reply('A102')
  await page.unroute('**/service/tasks/*/messages', loseResponse)
  await waitStatus(page,'已回答')
  await reply('请生成工单，注明商品有质量问题')
  await waitStatus(page,'待审核')
  assert.equal(catalogueReads, initialReads, 'task operations should not reload catalogue')
  // Simulate an older task outside the first page of history.
  await page.route('**/service/tasks', route => route.fulfill({json:[]}))
  await page.reload()
  await waitStatus(page,'待审核')
  await page.unroute('**/service/tasks')
  const other = await browser.newPage()
  other.setDefaultTimeout(12000)
  await other.addInitScript(() => localStorage.setItem('service_selected_task','removed-task'))
  await other.goto(url)
  await waitStatus(other,'待审核')
  await other.getByLabel('工单标题').fill('乙的未保存修改')
  await page.getByLabel('工单标题').fill('甲的最新审核意见')
  await click(page,'保存草稿修改')
  await page.getByRole('button',{name:'确认并创建工单'}).click({trial:true})
  await click(other,'保存草稿修改')
  await other.getByText('本地未保存的修改').waitFor()
  await other.waitForFunction(() => Array.from(document.querySelectorAll('input')).some(i=>i.value==='甲的最新审核意见'))
  assert.ok(await other.getByRole('button',{name:'确认并创建工单'}).isDisabled())
  await click(other,'恢复到编辑框')
  assert.equal(await other.getByLabel('工单标题').inputValue(),'乙的未保存修改')
  await click(page,'确认并创建工单')
  await waitStatus(page,'已建工单')
  await page.getByLabel('处理记录').fill('已核实订单并告知顾客')
  await click(page,'记录解决结果')
  await page.getByRole('heading',{name:/工单 .*已解决/}).waitFor()
  await page.reload()
  await page.getByRole('heading',{name:/工单 .*已解决/}).waitFor()
  await click(page,'反馈处理 Agent')
  await click(page,'知识库')
  await page.getByLabel('知识库名称').fill('验收资料')
  await click(page,'新建知识库')
  await page.getByLabel('选择文档').setInputFiles({name:'test.md',mimeType:'text/markdown',buffer:Buffer.from('火球技能伤害倍率调整到 1.35')})
  await click(page,'上传并分块')
  await page.getByText('已收录 1 个片段').waitFor()
  await page.getByLabel('检索关键词').fill('火球')
  await click(page,'试查原文')
  await page.locator('.agent-evidence').getByText(/1.35/).waitFor()
  await click(page,'使用此库分析反馈')
  await click(page,'提交并分析')
  await page.locator('.agent-evidence').getByText(/1.35/).waitFor()
  await page.getByRole('heading',{name:'待人工确认',exact:true}).waitFor()
  console.log('PASS: library upload, search, feedback evidence and draft')
  console.log('PASS: clarification, policy, reload, conflicting drafts, approval, resolution')
} finally {
  await browser?.close()
  await server?.close()
  if (child.pid && child.exitCode === null) {
    const closed = new Promise(resolve => child.once('close',resolve))
    child.kill()
    await closed
  }
  await rm(tmp,{recursive:true,force:true,maxRetries:4})
}
