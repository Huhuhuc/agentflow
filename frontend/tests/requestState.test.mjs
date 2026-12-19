import test from 'node:test'
import assert from 'node:assert/strict'
import { LatestRequest, ApiError, validateSession, pendingWrite } from '../src/requestState.ts'

function deferred() {
  let resolve, reject
  const promise = new Promise((yes, no) => { resolve = yes; reject = no })
  return { promise, resolve, reject }
}

test('slow old response cannot replace manually selected task', async () => {
  const requests = new LatestRequest(), old = deferred(), applied = []
  let oldSignal
  const first = requests.run(signal => { oldSignal = signal; return old.promise }, x => applied.push(x))
  await requests.run(async () => 'new-task', x => applied.push(x))
  old.resolve('old-task')
  await first
  assert.equal(oldSignal.aborted, true)
  assert.deepEqual(applied, ['new-task'])
})

test('polling skips an outstanding manual request', async () => {
  const requests = new LatestRequest(), manual = deferred(), applied = []
  const first = requests.run(() => manual.promise, x => applied.push(x))
  await requests.run(() => assert.fail('poll must not start'), () => {}, false)
  manual.resolve('selected-task')
  await first
  assert.deepEqual(applied, ['selected-task'])
})

test('obsolete errors and unmounted results do not update the page', async () => {
  const requests = new LatestRequest(), old = deferred()
  const first = requests.run(() => old.promise, () => assert.fail('obsolete result'))
  requests.cancel()
  old.reject(new Error('late failure'))
  await first
  const pending = deferred()
  const next = requests.run(() => pending.promise, () => assert.fail('unmounted result'))
  requests.cancel()
  pending.resolve('value')
  await next
})

test('current errors propagate and subsequent requests can succeed', async () => {
  const requests = new LatestRequest()
  await assert.rejects(requests.run(async () => { throw new Error('offline') }, () => {}), /offline/)
  let value
  await requests.run(async () => 'recovered', x => { value = x }, false)
  assert.equal(value, 'recovered')
})

test('valid sessions remain and expired sessions are cleared', async () => {
  let cleared = 0
  const clear = () => { cleared++ }
  assert.equal(await validateSession(async () => ({}), clear), true)
  assert.equal(cleared, 0)
  assert.equal(await validateSession(async () => { throw new ApiError(401, 'expired') }, clear), false)
  assert.equal(cleared, 1)
})

for (const error of [new TypeError('network offline'), new ApiError(503, 'unavailable'), new ApiError(403, 'forbidden')]) {
  test(`preserves login on ${error.message}`, async () => {
    await assert.rejects(validateSession(async () => { throw error }, () => assert.fail('must retain session')), error)
  })
}

test('uncertain writes survive reload, isolate user, tenant and operation and clear on success', async () => {
  const map = new Map()
  const storage = {getItem:k=>map.get(k), setItem:(k,v)=>map.set(k,v), removeItem:k=>map.delete(k)}
  const input = 'start:mock:private order'
  const issue = (tenant_id='a', id='u', s=input) => pendingWrite(storage,{tenant_id,id},s)
  const first = await issue()
  assert.equal((await issue()).key, first.key)
  assert.notEqual((await issue('b')).key, first.key)
  assert.notEqual((await issue('a','v')).key, first.key)
  assert.notEqual((await issue('a','u','reply:1:2:private order')).key, first.key)
  assert.ok(!JSON.stringify([...map]).includes('private order'))
  first.finish()
  assert.notEqual((await issue()).key, first.key)
})
