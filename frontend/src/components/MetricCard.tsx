interface MetricCardProps {
  label: string
  fundValue: number | null
  benchmarkValue: number | null
}

function pct(val: number | null): string {
  if (val === null) return '—'
  return `${(val * 100).toFixed(2)}%`
}

export default function MetricCard({ label, fundValue, benchmarkValue }: MetricCardProps) {
  const alpha =
    fundValue !== null && benchmarkValue !== null ? fundValue - benchmarkValue : null
  const positive = alpha !== null && alpha >= 0

  return (
    <div className="bg-white rounded-xl border border-gray-200 p-4 shadow-sm">
      <p className="text-xs text-gray-500 uppercase tracking-wide mb-2">{label}</p>
      <p className="text-2xl font-bold text-gray-900">{pct(fundValue)}</p>
      <div className="mt-1 flex items-center gap-2 text-sm">
        <span className="text-gray-400">vs {pct(benchmarkValue)}</span>
        {alpha !== null && (
          <span className={positive ? 'text-emerald-600 font-medium' : 'text-red-600 font-medium'}>
            {positive ? '+' : ''}
            {(alpha * 100).toFixed(2)}%
          </span>
        )}
      </div>
    </div>
  )
}
