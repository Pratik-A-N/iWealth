interface CaptureBadgeProps {
  upside: number | null
  downside: number | null
}

export type Personality = 'Ideal' | 'Bull Rider' | 'Defensive' | 'Worst'

export function classifyCapturePersonality(upside: number, downside: number): Personality {
  if (upside > 1 && downside < 1) return 'Ideal'
  if (upside > 1 && downside >= 1) return 'Bull Rider'
  if (upside <= 1 && downside < 1) return 'Defensive'
  return 'Worst'
}

const CONFIG: Record<
  Personality,
  { icon: string; bg: string; text: string; description: string }
> = {
  Ideal: {
    icon: '⭐',
    bg: 'bg-emerald-50 border-emerald-200',
    text: 'text-emerald-700',
    description: 'Captures upside well while limiting losses — the ideal profile.',
  },
  'Bull Rider': {
    icon: '📈',
    bg: 'bg-blue-50 border-blue-200',
    text: 'text-blue-700',
    description: 'Amplifies gains in bull markets but also magnifies losses in downturns.',
  },
  Defensive: {
    icon: '🛡️',
    bg: 'bg-yellow-50 border-yellow-200',
    text: 'text-yellow-700',
    description: 'Protects capital in downturns but tends to trail in rallies.',
  },
  Worst: {
    icon: '⚠️',
    bg: 'bg-red-50 border-red-200',
    text: 'text-red-700',
    description: 'Underperforms in both up and down markets.',
  },
}

export default function CaptureBadge({ upside, downside }: CaptureBadgeProps) {
  if (upside === null || downside === null) return null
  const type = classifyCapturePersonality(upside, downside)
  const c = CONFIG[type]

  return (
    <div className={`rounded-xl border p-4 ${c.bg}`}>
      <div className="flex items-center gap-3">
        <span className="text-3xl">{c.icon}</span>
        <div>
          <p className={`font-bold text-lg ${c.text}`}>{type}</p>
          <p className={`text-sm ${c.text} opacity-80`}>{c.description}</p>
        </div>
      </div>
    </div>
  )
}
