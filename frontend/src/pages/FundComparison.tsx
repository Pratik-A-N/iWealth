import { useState } from 'react'
import { classifyCapturePersonality, type Personality } from '../components/CaptureBadge'
import FeeVerdictChart from '../components/FeeVerdictChart'

interface CompareFund {
  slug: string
  name: string
  shortName: string
  category: string
  benchmark: string
  alpha5y: number
  raw3y: number
  upside: number
  downside: number
  beatBenchmarkPct: number
  annualTrackingError: number
}

const FUNDS: CompareFund[] = [
  {
    slug: 'mirae-large-cap',
    name: 'Mirae Asset Large Cap Fund',
    shortName: 'Mirae',
    category: 'Large Cap',
    benchmark: 'Nifty 100 TRI',
    alpha5y: -0.009,
    raw3y: 0.137,
    upside: 0.91,
    downside: 0.89,
    beatBenchmarkPct: 0.38,
    annualTrackingError: 0.018,
  },
  {
    slug: 'nippon-growth',
    name: 'Nippon India Growth Fund',
    shortName: 'Nippon',
    category: 'Mid Cap',
    benchmark: 'Nifty Midcap 150 TRI',
    alpha5y: 0.052,
    raw3y: 0.247,
    upside: 1.19,
    downside: 1.12,
    beatBenchmarkPct: 0.71,
    annualTrackingError: 0.09,
  },
  {
    slug: 'ppfas-flexi',
    name: 'Parag Parikh Flexi Cap Fund',
    shortName: 'PPFAS',
    category: 'Flexi Cap Fund',
    benchmark: 'Nifty 500 TRI',
    alpha5y: 0.018,
    raw3y: 0.158,
    upside: 1.05,
    downside: 0.97,
    beatBenchmarkPct: 0.62,
    annualTrackingError: 0.035,
  },
]

// P1 classifier (workflow.py classify_fund), translated for the static compare view:
// tracking error < 2%/yr is the industry "closet indexer" convention regardless of alpha sign.
type FeeVerdict = 'closet_index' | 'earns_fee' | 'lags_benchmark'

function classifyFeeVerdict(fund: CompareFund): FeeVerdict {
  if (fund.annualTrackingError < 0.02) return 'closet_index'
  return fund.alpha5y >= 0 ? 'earns_fee' : 'lags_benchmark'
}

const FEE_CHIP: Record<FeeVerdict, { label: string; className: string }> = {
  closet_index: { label: 'Closet index', className: 'bg-rose-50 text-rose-600' },
  earns_fee: { label: 'Earns its fee', className: 'bg-emerald-50 text-emerald-700' },
  lags_benchmark: { label: 'Lags benchmark', className: 'bg-rose-50 text-rose-600' },
}

const PERSONALITY_COPY: Record<Personality, { text: string; className: string }> = {
  Ideal: { text: 'Captures gains, cushions losses', className: 'text-emerald-600' },
  'Bull Rider': { text: 'Amplifies both — bigger swings', className: 'text-amber-600' },
  Defensive: { text: 'Cushions losses, lags in rallies', className: 'text-blue-600' },
  Worst: { text: 'Lags in both directions', className: 'text-red-600' },
}

function pct(v: number): string {
  return `${(v * 100).toFixed(1)}%`
}

function getBottomLine(a: CompareFund, va: FeeVerdict, b: CompareFund, vb: FeeVerdict): string {
  if (va === 'earns_fee' && vb === 'earns_fee') {
    return `Both ${a.shortName} and ${b.shortName} earn their fee — each beats its own benchmark. Pick by the risk profile you can stomach, not by the bigger number.`
  }
  if (va !== 'earns_fee' && vb !== 'earns_fee') {
    return `Neither ${a.shortName} nor ${b.shortName} strays far enough from its benchmark to clearly justify an active fee. Ask what each fee is buying you.`
  }
  const lagger = va === 'earns_fee' ? b : a
  const earner = va === 'earns_fee' ? a : b
  return `These aren't competitors — they're different tools. ${lagger.shortName} barely beats a cheap index fund, so ask what its fee buys you. ${earner.shortName} genuinely outperforms its benchmark — check the risk profile above to see what that ride looks like.`
}

function FundCard({ fund }: { fund: CompareFund }) {
  const verdict = classifyFeeVerdict(fund)
  const chip = FEE_CHIP[verdict]
  const personality = classifyCapturePersonality(fund.upside, fund.downside)
  const copy = PERSONALITY_COPY[personality]

  return (
    <div className="bg-white rounded-xl border border-gray-200 p-5 shadow-sm">
      <div className="flex items-center justify-between mb-4">
        <h3 className="font-semibold text-gray-900">{fund.shortName}</h3>
        <span className={`text-xs font-medium px-2.5 py-1 rounded-full ${chip.className}`}>
          {chip.label}
        </span>
      </div>
      <div className="space-y-3 text-sm">
        <div className="flex items-start justify-between">
          <span className="text-gray-500">Risk profile</span>
          <div className="text-right">
            <p className="font-medium text-gray-900">
              {pct(fund.upside)} up / {pct(fund.downside)} down
            </p>
            <p className={`text-xs mt-0.5 ${copy.className}`}>{copy.text}</p>
          </div>
        </div>
        <div className="flex items-center justify-between pt-2 border-t border-gray-100">
          <span className="text-gray-500">Beat benchmark</span>
          <span className="font-medium text-gray-900">{pct(fund.beatBenchmarkPct)} of years</span>
        </div>
      </div>
    </div>
  )
}

export default function FundComparison() {
  const [slugA, setSlugA] = useState('mirae-large-cap')
  const [slugB, setSlugB] = useState('nippon-growth')

  const fundA = FUNDS.find((f) => f.slug === slugA)!
  const fundB = FUNDS.find((f) => f.slug === slugB)!
  const categoryMismatch = fundA.category !== fundB.category
  const verdictA = classifyFeeVerdict(fundA)
  const verdictB = classifyFeeVerdict(fundB)

  return (
    <div>
      <h1 className="text-2xl font-bold text-gray-900 mb-6">Compare Funds</h1>

      {/* Fund selectors */}
      <div className="grid grid-cols-2 gap-4 mb-2">
        <select
          value={slugA}
          onChange={(e) => setSlugA(e.target.value)}
          className="border border-gray-300 rounded-lg px-3 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-blue-500"
        >
          {FUNDS.map((f) => (
            <option key={f.slug} value={f.slug}>{f.name}</option>
          ))}
        </select>
        <select
          value={slugB}
          onChange={(e) => setSlugB(e.target.value)}
          className="border border-gray-300 rounded-lg px-3 py-2 text-sm bg-white focus:outline-none focus:ring-2 focus:ring-blue-500"
        >
          {FUNDS.map((f) => (
            <option key={f.slug} value={f.slug}>{f.name}</option>
          ))}
        </select>
      </div>
      <div className="grid grid-cols-2 gap-4 mb-6">
        <span className="text-xs text-gray-500 bg-gray-100 rounded-full px-3 py-1 w-fit">
          {fundA.category} · {fundA.benchmark}
        </span>
        <span className="text-xs text-gray-500 bg-gray-100 rounded-full px-3 py-1 w-fit">
          {fundB.category} · {fundB.benchmark}
        </span>
      </div>

      {/* Category mismatch warning */}
      {categoryMismatch && (
        <div className="bg-amber-50 border border-amber-200 rounded-xl p-3 mb-6 flex items-start gap-2">
          <span>⚠️</span>
          <p className="text-sm text-amber-800">
            Different categories, different risk. Each fund is scored against its{' '}
            <span className="font-semibold">own</span> benchmark — not against the other. There is no
            single winner here.
          </p>
        </div>
      )}

      {/* Earns-its-fee diverging bar */}
      <div className="mb-6">
        <FeeVerdictChart funds={[fundA, fundB]} />
      </div>

      {/* Side-by-side fund cards */}
      <div className="grid grid-cols-2 gap-4 mb-6">
        <FundCard fund={fundA} />
        <FundCard fund={fundB} />
      </div>

      {/* Raw returns — demoted, with caveat */}
      <div className="bg-gray-50 border border-gray-200 rounded-xl p-4 mb-6">
        <p className="text-xs text-gray-400 mb-2">Raw returns — not directly comparable (different benchmarks)</p>
        <div className="flex items-center gap-6 text-sm">
          <span className="text-gray-600">
            {fundA.shortName} 3Y <span className="font-semibold text-gray-900">{pct(fundA.raw3y)}</span>
          </span>
          <span className="text-gray-600">
            {fundB.shortName} 3Y <span className="font-semibold text-gray-900">{pct(fundB.raw3y)}</span>
          </span>
          {categoryMismatch && (
            <span className="text-xs text-gray-400">
              ({fundA.category} vs {fundB.category} — structurally different, not "better")
            </span>
          )}
        </div>
      </div>

      {/* Bottom line — no winner declared */}
      <div className="bg-blue-50 border border-blue-100 rounded-xl p-4">
        <p className="text-sm text-blue-900 leading-relaxed">
          <span className="font-bold">Bottom line.</span>{' '}
          {getBottomLine(fundA, verdictA, fundB, verdictB)}
        </p>
      </div>

      <p className="text-center text-xs text-gray-400 mt-6">
        Static placeholder — full live comparison coming soon
      </p>
    </div>
  )
}
