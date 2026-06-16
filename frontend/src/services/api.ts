const BASE_URL = 'http://localhost:8000'

export interface StepCard {
  concept_id: string
  title: string
  analogy: string
  numbers: string
  bridge: string
}

export interface ExplanationData {
  steps: StepCard[] | null
  reasoning: string | null
  edge_case_type: string | null
  explanation_status: string
  explanation_quality: string | null
}

export async function getFunds() {
  const res = await fetch(`${BASE_URL}/funds`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function getFundMetrics(slug: string) {
  const res = await fetch(`${BASE_URL}/funds/${slug}/metrics`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function getFundHistory(
  slug: string,
  from?: string,
  to?: string,
  benchmarkSource: 'tri' | 'mcwb' = 'tri',
) {
  const params = new URLSearchParams()
  if (from) params.set('from', from)
  if (to) params.set('to', to)
  params.set('benchmark_source', benchmarkSource)
  const res = await fetch(`${BASE_URL}/funds/${slug}/history?${params.toString()}`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}


export async function regenerateExplanation(
  slug: string,
): Promise<{ explanation: ExplanationData }> {
  const res = await fetch(`${BASE_URL}/funds/${slug}/regenerate`, { method: 'POST' })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail?.message || err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export async function generateExplanation(
  slug: string,
  provider: 'grok' | 'anthropic' | 'openai',
  apiKey: string,
): Promise<{ explanation: ExplanationData }> {
  const res = await fetch(`${BASE_URL}/funds/${slug}/explain`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ provider, api_key: apiKey }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail?.message || err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}
