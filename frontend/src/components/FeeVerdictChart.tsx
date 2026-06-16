import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  ReferenceLine,
  Cell,
  LabelList,
  ResponsiveContainer,
} from 'recharts'

interface FeeVerdictChartProps {
  funds: { shortName: string; alpha5y: number }[]
}

function fmtAlpha(v: number): string {
  return `${v >= 0 ? '+' : ''}${v.toFixed(1)}%`
}

interface LabelProps {
  x?: number | string
  y?: number | string
  width?: number | string
  height?: number | string
  value?: number | string
  index?: number
}

function endLabel(props: LabelProps, names: string[]) {
  const x = Number(props.x ?? 0)
  const y = Number(props.y ?? 0)
  const width = Number(props.width ?? 0)
  const height = Number(props.height ?? 0)
  const value = Number(props.value ?? 0)
  const index = props.index ?? 0
  const positive = value >= 0
  const tipX = x + width
  const textX = positive ? tipX + 8 : tipX - 8
  return (
    <text
      x={textX}
      y={y + height / 2}
      dy={4}
      textAnchor={positive ? 'start' : 'end'}
      fontSize={12}
      fontWeight={600}
      fill={positive ? '#059669' : '#dc2626'}
    >
      {names[index]} {fmtAlpha(value)}
    </text>
  )
}

export default function FeeVerdictChart({ funds }: FeeVerdictChartProps) {
  const data = funds.map((f) => ({ name: f.shortName, value: parseFloat((f.alpha5y * 100).toFixed(1)) }))
  const maxAbs = Math.max(...data.map((d) => Math.abs(d.value)), 1)
  const domain: [number, number] = [-maxAbs * 1.8, maxAbs * 1.8]
  const names = data.map((d) => d.name)

  return (
    <div className="bg-white rounded-xl border border-gray-200 p-4 shadow-sm">
      <p className="text-sm text-gray-500 mb-1">
        Earns its fee? <span className="text-gray-400">— return above its own benchmark, per year (5Y)</span>
      </p>
      <ResponsiveContainer width="100%" height={140}>
        <BarChart data={data} layout="vertical" margin={{ top: 24, right: 60, left: 60, bottom: 5 }}>
          <XAxis type="number" domain={domain} hide />
          <YAxis type="category" dataKey="name" hide />
          <ReferenceLine
            x={0}
            stroke="#9ca3af"
            label={{ value: 'matches benchmark', position: 'top', fill: '#6b7280', fontSize: 11 }}
          />
          <Bar dataKey="value" barSize={28} radius={3} isAnimationActive={false}>
            {data.map((d, i) => (
              <Cell key={i} fill={d.value >= 0 ? '#10b981' : '#ef4444'} />
            ))}
            <LabelList dataKey="value" content={(props) => endLabel(props, names)} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}
