import { useState } from 'react'
import type { StepCard } from '../services/api'

interface Props {
  steps: StepCard[]
  isCustom?: boolean
  quality?: string | null
  loading?: boolean
}

const PILL_LABELS: Record<string, string> = {
  absolute_return: 'Absolute Return',
  cagr: 'CAGR',
  benchmark: 'Benchmark',
  capture_ratio: 'Capture Ratio',
  verdict: 'Verdict',
}

export default function StoryboardCard({ steps, isCustom, quality, loading }: Props) {
  const [current, setCurrent] = useState(0)

  if (!steps || steps.length === 0) return null

  const step = steps[current]
  const total = steps.length

  return (
    <div className="relative bg-white border border-blue-200 rounded-xl overflow-hidden shadow-sm">
      {/* Loading overlay */}
      {loading && (
        <div className="absolute inset-0 bg-white/80 flex flex-col items-center justify-center z-10 rounded-xl">
          <div className="w-8 h-8 border-4 border-blue-200 border-t-blue-600 rounded-full animate-spin mb-3" />
          <p className="text-sm text-blue-700 font-medium">Generating storyboard…</p>
          <p className="text-xs text-gray-400 mt-1">This takes 10–20 seconds</p>
        </div>
      )}

      {/* Header */}
      <div className="bg-blue-50 border-b border-blue-100 px-4 py-3">
        <div className="flex items-center gap-2 mb-2">
          <span className="text-lg">🤖</span>
          <span className="font-semibold text-blue-900 text-sm">AI Storyboard</span>
          {isCustom && <span className="text-xs font-normal text-blue-500">(custom key)</span>}
          {quality && <span className="text-xs font-normal text-blue-400">· quality: {quality}</span>}
        </div>

        {/* Concept pills */}
        <div className="flex gap-1.5 flex-wrap">
          {steps.map((s, i) => (
            <button
              key={s.concept_id}
              onClick={() => setCurrent(i)}
              className={`px-3 py-1 rounded-full text-xs font-medium transition-colors whitespace-nowrap ${
                i === current
                  ? 'bg-blue-600 text-white'
                  : 'bg-white text-blue-600 border border-blue-200 hover:bg-blue-100'
              }`}
            >
              {PILL_LABELS[s.concept_id] ?? s.concept_id}
            </button>
          ))}
        </div>
      </div>

      {/* Card body */}
      <div className="p-5 space-y-4">
        <p className="text-xs text-blue-400 font-medium uppercase tracking-wide">
          Step {current + 1} of {total}
        </p>
        <h3 className="text-lg font-semibold text-gray-900">{step.title}</h3>

        {/* Analogy */}
        <div className="bg-amber-50 border border-amber-100 rounded-lg px-4 py-3">
          <p className="text-sm text-amber-900 leading-relaxed italic">{step.analogy}</p>
        </div>

        {/* Fund-specific numbers */}
        <p className="text-sm text-gray-700 leading-relaxed">{step.numbers}</p>

        {/* Bridge */}
        {step.bridge && (
          <>
            <hr className="border-gray-100" />
            <p className="text-sm text-gray-500 italic">{step.bridge} →</p>
          </>
        )}
      </div>

      {/* Navigation */}
      <div className="flex justify-between items-center px-5 pb-4 pt-1">
        <button
          onClick={() => setCurrent((c) => Math.max(0, c - 1))}
          disabled={current === 0}
          className="px-3 py-1.5 text-sm font-medium text-gray-600 border border-gray-200 rounded-lg hover:bg-gray-50 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
        >
          ← Previous
        </button>
        <span className="text-xs text-gray-400">{current + 1} / {total}</span>
        <button
          onClick={() => setCurrent((c) => Math.min(total - 1, c + 1))}
          disabled={current === total - 1}
          className="px-3 py-1.5 text-sm font-medium text-gray-600 border border-gray-200 rounded-lg hover:bg-gray-50 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
        >
          Next →
        </button>
      </div>
    </div>
  )
}
