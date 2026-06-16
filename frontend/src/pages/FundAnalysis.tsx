import { useState, useEffect, useRef } from 'react'
import { useSearchParams } from 'react-router-dom'
import { getFunds, getFundMetrics, getFundHistory, generateExplanation, regenerateExplanation } from '../services/api'
import type { ExplanationData, StepCard } from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import MetricCard from '../components/MetricCard'
import CaptureCard from '../components/CaptureCard'
import RollingReturnsChart from '../components/RollingReturnsChart'
import CaptureBadge from '../components/CaptureBadge'
import StoryboardCard from '../components/StoryboardCard'

interface Fund {
  slug: string
  scheme_name: string
  amc_name: string
  category: string
  benchmark: string
  inception_date: string
  is_active: boolean
}

interface RollingPoint {
  month: string
  fund: number
  benchmark: number
}

interface MetricsData {
  fund: { slug: string; scheme_name: string; benchmark: string }
  as_of_date: string
  returns: {
    fund_1y: number | null
    fund_3y: number | null
    fund_5y: number | null
    benchmark_1y: number | null
    benchmark_3y: number | null
    benchmark_5y: number | null
    insufficient_history: boolean
  }
  capture_ratios: {
    upside: number | null
    downside: number | null
    months_skipped: number
  }
  rolling_returns: RollingPoint[]
  explanation: {
    steps: StepCard[] | null
    reasoning: string | null
    edge_case_type: string | null
    explanation_status: string
    explanation_quality: string | null
  }
}

const FALLBACK_FUNDS = [
  { slug: 'mirae-large-cap', scheme_name: 'Mirae Asset Large Cap Fund Direct Growth' },
  { slug: 'nippon-growth', scheme_name: 'Nippon India Growth Fund Direct Growth' },
  { slug: 'ppfas-flexi', scheme_name: 'Parag Parikh Flexi Cap Fund Direct Growth' },
]

const NIFTY100_BENCHMARK = 'Nifty 100 TRI'

function computeRolling12m(
  history: { month: string; nav: number | null; benchmark_return: number | null }[]
): RollingPoint[] {
  const results: RollingPoint[] = []
  for (let i = 12; i < history.length; i++) {
    const windowEnd = history[i]
    const windowStart = history[i - 12]
    if (!windowEnd.nav || !windowStart.nav) continue

    const fundReturn = windowEnd.nav / windowStart.nav - 1

    let bmCumulative = 1.0
    let bmMissing = false
    for (let j = i - 11; j <= i; j++) {
      const r = history[j].benchmark_return
      if (r === null) { bmMissing = true; break }
      bmCumulative *= (1 + r)
    }
    if (bmMissing) continue

    results.push({
      month: windowEnd.month,
      fund: fundReturn,
      benchmark: bmCumulative - 1,
    })
  }
  return results
}

export default function FundAnalysis() {
  const [searchParams] = useSearchParams()
  const [funds, setFunds] = useState<Pick<Fund, 'slug' | 'scheme_name'>[]>(FALLBACK_FUNDS)
  const [selectedSlug, setSelectedSlug] = useState(searchParams.get('fund') || 'mirae-large-cap')
  const [metrics, setMetrics] = useState<MetricsData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [benchmarkSource, setBenchmarkSource] = useState<'tri' | 'mcwb'>('tri')
  const [mcwbRolling, setMcwbRolling] = useState<RollingPoint[] | null>(null)
  const [mcwbLoading, setMcwbLoading] = useState(false)

  // Regenerate (server key, persists to DB)
  const [regenStoredLoading, setRegenStoredLoading] = useState(false)
  const [regenStoredError, setRegenStoredError] = useState<string | null>(null)
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null)

  // "Try with your own key" panel state
  const [regenOpen, setRegenOpen] = useState(false)
  const [regenProvider, setRegenProvider] = useState<'grok' | 'anthropic' | 'openai'>('grok')
  const [regenApiKey, setRegenApiKey] = useState('')
  const [regenLoading, setRegenLoading] = useState(false)
  const [regenError, setRegenError] = useState<string | null>(null)
  const [customExplanation, setCustomExplanation] = useState<ExplanationData | null>(null)

  useEffect(() => {
    const fundParam = searchParams.get('fund')
    if (fundParam && fundParam !== selectedSlug) setSelectedSlug(fundParam)
  }, [searchParams])

  useEffect(() => {
    getFunds()
      .then((data: { funds: Fund[] }) => {
        if (data.funds?.length) setFunds(data.funds)
      })
      .catch(() => {})
  }, [])

  useEffect(() => {
    setLoading(true)
    setError(null)
    setMetrics(null)
    setBenchmarkSource('tri')
    setMcwbRolling(null)
    setCustomExplanation(null)
    setRegenError(null)
    getFundMetrics(selectedSlug)
      .then((data: MetricsData) => {
        setMetrics(data)
        setLoading(false)
      })
      .catch((err: Error) => {
        setError(err.message || 'Failed to load. Is the backend running at localhost:8000?')
        setLoading(false)
      })
  }, [selectedSlug])

  // Poll every 5s when explanation is pending (boot runner may still be running)
  useEffect(() => {
    if (!metrics || metrics.explanation.explanation_status !== 'pending') {
      if (pollRef.current) { clearInterval(pollRef.current); pollRef.current = null }
      return
    }
    if (pollRef.current) return  // already polling
    pollRef.current = setInterval(() => {
      getFundMetrics(selectedSlug)
        .then((data: MetricsData) => {
          if (data.explanation.explanation_status === 'ready') {
            setMetrics(data)
            clearInterval(pollRef.current!)
            pollRef.current = null
          }
        })
        .catch(() => {})
    }, 5000)
    return () => {
      if (pollRef.current) { clearInterval(pollRef.current); pollRef.current = null }
    }
  }, [metrics?.explanation.explanation_status, selectedSlug])

  useEffect(() => {
    if (benchmarkSource !== 'mcwb' || !metrics) return
    if (mcwbRolling !== null) return

    setMcwbLoading(true)
    getFundHistory(selectedSlug, undefined, undefined, 'mcwb')
      .then((data: { history: { month: string; nav: number | null; benchmark_return: number | null }[] }) => {
        setMcwbRolling(computeRolling12m(data.history))
        setMcwbLoading(false)
      })
      .catch(() => setMcwbLoading(false))
  }, [benchmarkSource, metrics, selectedSlug, mcwbRolling])

  async function handleGenerate() {
    if (!metrics) return
    setRegenLoading(true)
    setRegenError(null)
    try {
      const data = await generateExplanation(selectedSlug, regenProvider, regenApiKey)
      setCustomExplanation(data.explanation)
    } catch (err: unknown) {
      setRegenError(err instanceof Error ? err.message : 'Generation failed')
    } finally {
      setRegenLoading(false)
    }
  }

  async function handleRegenerate() {
    setRegenStoredLoading(true)
    setRegenStoredError(null)
    try {
      const data = await regenerateExplanation(selectedSlug)
      setMetrics((prev) => prev ? { ...prev, explanation: data.explanation } : prev)
    } catch (err: unknown) {
      setRegenStoredError(err instanceof Error ? err.message : 'Regeneration failed')
    } finally {
      setRegenStoredLoading(false)
    }
  }

  const explanationToShow = customExplanation ?? metrics?.explanation ?? null

  return (
    <div>
      {/* Page header + fund selector */}
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-bold text-gray-900">Fund Analysis</h1>
        <select
          value={selectedSlug}
          onChange={(e) => setSelectedSlug(e.target.value)}
          className="border border-gray-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
        >
          {funds.map((f) => (
            <option key={f.slug} value={f.slug}>
              {f.scheme_name}
            </option>
          ))}
        </select>
      </div>

      {loading && <LoadingSpinner />}

      {error && (
        <div className="bg-red-50 border border-red-200 rounded-xl p-5 text-red-700">
          <p className="font-semibold">Error loading fund data</p>
          <p className="text-sm mt-1">{error}</p>
        </div>
      )}

      {metrics && !loading && (
        <div className="space-y-6">
          {/* Fund identity */}
          <div>
            <h2 className="text-xl font-semibold text-gray-900">{metrics.fund.scheme_name}</h2>
            <p className="text-sm text-gray-500 mt-0.5">
              Benchmark: <span className="font-medium text-gray-700">{metrics.fund.benchmark}</span>
              &nbsp;·&nbsp;As of {metrics.as_of_date}
            </p>
          </div>

          {/* AI Storyboard — hero position */}
          {explanationToShow?.explanation_status === 'ready' && explanationToShow.steps ? (
            <div className="space-y-2">
              <StoryboardCard
                steps={explanationToShow.steps}
                isCustom={customExplanation !== null}
                quality={explanationToShow.explanation_quality}
                loading={regenStoredLoading}
              />
              {/* Regenerate button — uses server key, persists to DB */}
              <div className="flex items-center gap-3">
                <button
                  onClick={handleRegenerate}
                  disabled={regenStoredLoading}
                  className="text-xs text-gray-400 hover:text-blue-600 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                >
                  {regenStoredLoading ? 'Regenerating…' : '↺ Regenerate'}
                </button>
                {regenStoredError && (
                  <p className="text-xs text-red-500">{regenStoredError}</p>
                )}
              </div>
            </div>
          ) : (
            /* Skeleton — shown while boot runner is generating (polls every 5s) */
            <div className="bg-white border border-blue-100 rounded-xl overflow-hidden shadow-sm animate-pulse">
              <div className="bg-blue-50 border-b border-blue-100 px-4 py-3">
                <div className="flex items-center gap-2 mb-2">
                  <div className="w-5 h-5 bg-blue-200 rounded-full" />
                  <div className="w-28 h-4 bg-blue-200 rounded" />
                </div>
                <div className="flex gap-1.5">
                  {['Absolute Return', 'CAGR', 'Benchmark', 'Capture Ratio', 'Verdict'].map((label) => (
                    <div key={label} className="px-3 py-1 bg-blue-100 rounded-full text-xs text-blue-300 whitespace-nowrap">
                      {label}
                    </div>
                  ))}
                </div>
              </div>
              <div className="p-5 space-y-3">
                <div className="w-16 h-3 bg-gray-100 rounded" />
                <div className="w-48 h-5 bg-gray-200 rounded" />
                <div className="bg-amber-50 rounded-lg px-4 py-3 space-y-2">
                  <div className="h-3 bg-amber-100 rounded w-full" />
                  <div className="h-3 bg-amber-100 rounded w-4/5" />
                </div>
                <div className="space-y-1.5">
                  <div className="h-3 bg-gray-100 rounded w-full" />
                  <div className="h-3 bg-gray-100 rounded w-3/4" />
                </div>
              </div>
              <div className="px-5 pb-4 pt-1 flex justify-between">
                <div className="w-20 h-7 bg-gray-100 rounded-lg" />
                <div className="w-16 h-7 bg-gray-100 rounded-lg" />
              </div>
              <p className="text-center text-xs text-blue-400 pb-3">
                Generating AI storyboard… checking every 5 s
              </p>
            </div>
          )}

          {/* "Try with your own key" panel */}
          <div className="border border-gray-200 rounded-xl overflow-hidden">
            <button
              onClick={() => setRegenOpen(!regenOpen)}
              className="w-full flex items-center justify-between px-4 py-3 text-sm font-medium text-gray-600 hover:bg-gray-50 transition-colors"
            >
              <span>Try with your own key</span>
              <span className="text-gray-400 text-xs">{regenOpen ? '▲' : '▼'}</span>
            </button>
            {regenOpen && (
              <div className="px-4 pb-4 pt-1 border-t border-gray-100 space-y-3">
                <div className="flex gap-3 flex-wrap">
                  <div className="flex flex-col gap-1">
                    <label className="text-xs text-gray-500 font-medium">Provider</label>
                    <select
                      value={regenProvider}
                      onChange={(e) => setRegenProvider(e.target.value as 'grok' | 'anthropic' | 'openai')}
                      className="border border-gray-300 rounded-lg px-3 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
                    >
                      <option value="grok">Grok (xAI)</option>
                      <option value="anthropic">Anthropic</option>
                      <option value="openai">OpenAI</option>
                    </select>
                  </div>
                  <div className="flex flex-col gap-1 flex-1 min-w-48">
                    <label className="text-xs text-gray-500 font-medium">
                      API Key <span className="font-normal">(uses project default if blank)</span>
                    </label>
                    <input
                      type="password"
                      value={regenApiKey}
                      onChange={(e) => setRegenApiKey(e.target.value)}
                      placeholder={regenProvider === 'grok' ? 'xai-...' : regenProvider === 'anthropic' ? 'sk-ant-...' : 'sk-...'}
                      className="border border-gray-300 rounded-lg px-3 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                  </div>
                </div>
                <div className="flex items-center gap-3">
                  <button
                    onClick={handleGenerate}
                    disabled={regenLoading}
                    className="px-4 py-1.5 bg-blue-600 text-white text-sm font-medium rounded-lg hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                  >
                    {regenLoading ? 'Generating…' : 'Generate'}
                  </button>
                  {customExplanation && !regenLoading && (
                    <button
                      onClick={() => setCustomExplanation(null)}
                      className="text-xs text-gray-400 hover:text-gray-600"
                    >
                      Reset to stored
                    </button>
                  )}
                </div>
                {regenError && (
                  <p className="text-sm text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">
                    {regenError}
                  </p>
                )}
              </div>
            )}
          </div>

          {/* 4-card summary row: 1Y / 3Y / 5Y / Capture */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <MetricCard
              label="1Y Return"
              fundValue={metrics.returns.fund_1y}
              benchmarkValue={metrics.returns.benchmark_1y}
            />
            <MetricCard
              label="3Y CAGR"
              fundValue={metrics.returns.fund_3y}
              benchmarkValue={metrics.returns.benchmark_3y}
            />
            <MetricCard
              label="5Y CAGR"
              fundValue={metrics.returns.fund_5y}
              benchmarkValue={metrics.returns.benchmark_5y}
            />
            <CaptureCard
              upside={metrics.capture_ratios.upside}
              downside={metrics.capture_ratios.downside}
            />
          </div>

          {/* Benchmark source toggle — Nifty 100 only */}
          {metrics.fund.benchmark === NIFTY100_BENCHMARK && (
            <div className="flex items-center gap-3">
              <span className="text-sm text-gray-500 font-medium">Benchmark source:</span>
              <div className="flex rounded-lg border border-gray-200 overflow-hidden">
                {(['tri', 'mcwb'] as const).map((src) => (
                  <button
                    key={src}
                    onClick={() => setBenchmarkSource(src)}
                    className={`px-4 py-1.5 text-sm font-medium transition-colors ${
                      benchmarkSource === src
                        ? 'bg-blue-600 text-white'
                        : 'bg-white text-gray-600 hover:bg-gray-50'
                    }`}
                  >
                    {src === 'tri' ? 'Official TRI' : 'MCWB Reconstructed'}
                  </button>
                ))}
              </div>
              {benchmarkSource === 'mcwb' && (
                <span className="text-xs text-gray-400">
                  Nifty 100 monthly returns reconstructed from constituent market-cap weights
                </span>
              )}
            </div>
          )}

          {/* Rolling returns chart */}
          {(() => {
            const rollingData = benchmarkSource === 'mcwb' && metrics.fund.benchmark === NIFTY100_BENCHMARK
              ? (mcwbRolling ?? [])
              : metrics.rolling_returns
            const benchLabel = benchmarkSource === 'mcwb'
              ? `${metrics.fund.benchmark} (MCWB)`
              : metrics.fund.benchmark

            if (mcwbLoading) {
              return <LoadingSpinner />
            }
            return rollingData.length > 0 ? (
              <RollingReturnsChart
                data={rollingData}
                fundName={metrics.fund.scheme_name}
                benchmarkName={benchLabel}
              />
            ) : null
          })()}

          {/* Capture personality badge */}
          <CaptureBadge
            upside={metrics.capture_ratios.upside}
            downside={metrics.capture_ratios.downside}
          />

          {metrics.returns.insufficient_history && (
            <p className="text-sm text-yellow-600">
              ⚠️ Insufficient history for one or more return periods.
            </p>
          )}
        </div>
      )}
    </div>
  )
}
