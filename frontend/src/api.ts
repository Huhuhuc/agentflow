import { ApiError, validateSession } from './requestState'

export const BASE = import.meta.env.VITE_API_URL ?? 'http://127.0.0.1:8000/api/v1'

let sessionPromise: Promise<void> | null = null
export function bootstrapSession() {
  if (!sessionPromise) sessionPromise = initializeSession().finally(() => { sessionPromise = null })
  return sessionPromise
}

async function initializeSession() {
  if (localStorage.getItem('agentflow_token')) {
    if (await validateSession(() => api('/auth/me'),
      () => localStorage.removeItem('agentflow_token'))) return
  }
  const config = await fetch(BASE + '/auth/config').then(r => { if (!r.ok) throw new Error('API unavailable'); return r.json() })
  if (!config.demo_mode) throw new ApiError(401, '请使用自己的账号登录')
  const response = await fetch(`${BASE}/auth/login`, { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({email:'demo@agentflow.dev',password:'demo1234'}) })
  if (!response.ok) throw new Error('Unable to login to demo account')
  const data = await response.json()
  localStorage.setItem('agentflow_token', data.access_token)
}

export async function api(path: string, init: RequestInit = {}) {
  const token = localStorage.getItem('agentflow_token')
  const response = await fetch(`${BASE}${path}`, { ...init, headers:{...(init.body instanceof FormData ? {} : {'Content-Type':'application/json'}), ...(token ? {Authorization:`Bearer ${token}`} : {}), ...(init.headers ?? {})} })
  if (!response.ok) throw new ApiError(response.status, (await response.text()) || `Request failed: ${response.status}`)
  return response.json()
}
