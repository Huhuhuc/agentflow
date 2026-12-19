/** Only the latest requested view may publish results or errors. */
export class LatestRequest {
  private controller: AbortController | null = null

  cancel() {
    this.controller?.abort()
    this.controller = null
  }

  async run<T>(load: (signal: AbortSignal) => Promise<T>, apply: (value: T) => void,
               replace = true): Promise<void> {
    if (!replace && this.controller) return
    this.cancel()
    const controller = new AbortController()
    this.controller = controller
    try {
      const result = await load(controller.signal)
      if (this.controller === controller) apply(result)
    } catch (error) {
      if (this.controller === controller) throw error
    } finally {
      if (this.controller === controller) this.controller = null
    }
  }
}

export class ApiError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

/** A transport/server failure must not discard a valid user session. */
export async function validateSession(check: () => Promise<unknown>, clear: () => void) {
  try {
    await check()
    return true
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 401) throw error
    clear()
    return false
  }
}


/** Persist only an opaque digest and a random key, never message text or credentials. */
export async function pendingWrite(storage: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>,
  user: { tenant_id: string; id: string }, signature: string) {
  const bytes = new TextEncoder().encode(JSON.stringify([user.tenant_id, user.id, signature]))
  const hash = await crypto.subtle.digest('SHA-256', bytes)
  const slot = 'service.pending.' + Array.from(new Uint8Array(hash), n => n.toString(16).padStart(2, '0')).join('')
  const previous = storage.getItem(slot)
  const key = previous ?? crypto.randomUUID()
  if (!previous) storage.setItem(slot, key)
  return { key, finish() { if (storage.getItem(slot) === key) storage.removeItem(slot) } }
}
