interface CaptureCardProps {
  upside: number | null
  downside: number | null
}

function pct(val: number | null): string {
  if (val === null) return '—'
  return `${(val * 100).toFixed(1)}%`
}

export default function CaptureCard({ upside, downside }: CaptureCardProps) {
  return (
    <div className="bg-white rounded-xl border border-gray-200 p-4 shadow-sm">
      <p className="text-xs text-gray-500 uppercase tracking-wide mb-3">Capture Ratios</p>
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <span className="text-sm text-gray-600">▲ Upside</span>
          <span
            className={`text-xl font-bold ${
              upside !== null && upside > 1 ? 'text-emerald-600' : 'text-red-500'
            }`}
          >
            {pct(upside)}
          </span>
        </div>
        <div className="flex items-center justify-between">
          <span className="text-sm text-gray-600">▼ Downside</span>
          <span
            className={`text-xl font-bold ${
              downside !== null && downside < 1 ? 'text-emerald-600' : 'text-red-500'
            }`}
          >
            {pct(downside)}
          </span>
        </div>
      </div>
    </div>
  )
}
