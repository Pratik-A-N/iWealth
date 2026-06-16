import { Link } from 'react-router-dom'

interface Holding {
  slug: string
  name: string
  category: string
  value: number
  rawReturn: number
  alpha: number
  color: string
}

const PORTFOLIO = {
  totalValue: 234500,
  rawReturn: 0.142,
  blendedAlpha: 0.024,
}

const HOLDINGS: Holding[] = [
  {
    slug: 'nippon-growth',
    name: 'Nippon India Growth',
    category: 'Mid Cap',
    value: 82000,
    rawReturn: 0.228,
    alpha: 0.052,
    color: '#10b981',
  },
  {
    slug: 'ppfas-flexi',
    name: 'Parag Parikh Flexi Cap',
    category: 'Flexi Cap',
    value: 46800,
    rawReturn: 0.151,
    alpha: 0.033,
    color: '#f97316',
  },
  {
    slug: 'mirae-large-cap',
    name: 'Mirae Asset Large Cap',
    category: 'Large Cap',
    value: 105700,
    rawReturn: 0.058,
    alpha: -0.004,
    color: '#3b82f6',
  },
]

const TOTAL_VALUE = HOLDINGS.reduce((sum, h) => sum + h.value, 0)

function rupees(v: number): string {
  return `₹${Math.round(v).toLocaleString('en-IN')}`
}

function lakh(v: number): string {
  return (Math.floor(v / 1000) / 100).toFixed(2)
}

function pct(v: number): string {
  return `${v >= 0 ? '+' : ''}${(v * 100).toFixed(1)}%`
}

function weightOf(h: Holding): number {
  return h.value / TOTAL_VALUE
}

const ranked = [...HOLDINGS].sort((a, b) => b.alpha - a.alpha)
const biggest = HOLDINGS.reduce((a, b) => (weightOf(b) > weightOf(a) ? b : a))
const weakest = ranked[ranked.length - 1]
const biggestIsWeakest = biggest.slug === weakest.slug && weakest.alpha < 0

export default function Portfolio() {
  const maxWeight = Math.max(...HOLDINGS.map(weightOf))

  return (
    <div>
      {/* Hero — total value + blended own-benchmark alpha, raw return demoted */}
      <div className="flex items-start justify-between mb-6">
        <div>
          <p className="text-sm text-gray-400">My portfolio</p>
          <p className="text-3xl font-bold text-gray-900 mt-1">{rupees(PORTFOLIO.totalValue)}</p>
        </div>
        <div className="text-right">
          <p className="text-xl font-bold text-emerald-600">
            {pct(PORTFOLIO.blendedAlpha)}{' '}
            <span className="text-sm font-normal text-gray-500">vs a matching mix of index funds</span>
          </p>
          <p className="text-sm text-gray-400 mt-0.5">raw return {pct(PORTFOLIO.rawReturn)}</p>
        </div>
      </div>

      {/* Weak-link callout */}
      {biggestIsWeakest && (
        <div className="bg-amber-50 border border-amber-200 rounded-xl p-3 mb-6 flex items-start gap-2">
          <span>⚠️</span>
          <p className="text-sm text-amber-800">
            Your biggest holding is your weakest fund.{' '}
            <span className="font-semibold">
              ₹{lakh(biggest.value)}L in {biggest.name} ({(weightOf(biggest) * 100).toFixed(0)}% of your money)
            </span>{' '}
            is trailing its benchmark — you could have indexed it for less.
          </p>
        </div>
      )}

      {/* Holdings — ranked by whether each fund earns its fee */}
      <p className="text-xs text-gray-500 uppercase tracking-wide font-semibold mb-3">
        Ranked by whether each fund earns its fee
      </p>
      <div className="space-y-3 mb-6">
        {ranked.map((h) => {
          const isWeakLink = h.slug === weakest.slug && h.alpha < 0
          const positive = h.alpha >= 0
          return (
            <Link
              key={h.slug}
              to={`/?fund=${h.slug}`}
              className={`block bg-white rounded-xl border p-4 shadow-sm hover:shadow-md transition-shadow ${
                isWeakLink ? 'border-amber-300' : 'border-gray-200'
              }`}
            >
              <div className="flex items-center justify-between">
                <div>
                  <div className="flex items-center gap-2">
                    <p className="font-semibold text-gray-900">{h.name}</p>
                    {isWeakLink && (
                      <span className="text-xs font-medium bg-amber-100 text-amber-700 px-2 py-0.5 rounded-full">
                        weak link
                      </span>
                    )}
                  </div>
                  <p className="text-sm text-gray-500 mt-0.5">
                    {rupees(h.value)} · {h.category}
                    {isWeakLink && ` · ${(weightOf(h) * 100).toFixed(0)}% of portfolio`}
                  </p>
                </div>
                <div className="flex items-center gap-3">
                  <div className="text-right">
                    <p className={`font-bold ${positive ? 'text-emerald-600' : 'text-red-600'}`}>
                      {pct(h.alpha)} <span className="text-sm font-normal text-gray-400">vs benchmark</span>
                    </p>
                    <p className="text-sm text-gray-400 mt-0.5">raw {pct(h.rawReturn)}</p>
                  </div>
                  <span className="text-gray-300">›</span>
                </div>
              </div>
            </Link>
          )
        })}
      </div>

      {/* Concentration — replaces the allocation donut */}
      <div className="bg-white rounded-xl border border-gray-200 p-4 shadow-sm">
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-sm font-semibold text-gray-700">Concentration</h3>
          {maxWeight > 0.4 && (
            <span className="text-xs text-amber-600 font-medium">
              ⚠️ {(maxWeight * 100).toFixed(0)}% in one fund
            </span>
          )}
        </div>
        <div className="flex h-3 rounded-full overflow-hidden">
          {HOLDINGS.map((h) => (
            <div
              key={h.slug}
              style={{ width: `${weightOf(h) * 100}%`, backgroundColor: h.color }}
            />
          ))}
        </div>
        <div className="flex items-center gap-4 mt-3">
          {HOLDINGS.map((h) => (
            <span key={h.slug} className="flex items-center gap-1.5 text-xs text-gray-600">
              <span className="w-2 h-2 rounded-full" style={{ backgroundColor: h.color }} />
              {h.name.split(' ')[0]} {(weightOf(h) * 100).toFixed(0)}%
            </span>
          ))}
        </div>
      </div>

      <p className="text-center text-xs text-gray-400 mt-6">
        Static placeholder — live portfolio tracking coming soon
      </p>
    </div>
  )
}
