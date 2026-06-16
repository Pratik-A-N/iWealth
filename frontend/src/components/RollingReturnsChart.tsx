import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
} from 'recharts'

interface DataPoint {
  month: string
  fund: number
  benchmark: number
}

interface RollingReturnsChartProps {
  data: DataPoint[]
  fundName: string
  benchmarkName: string
}

function formatMonth(dateStr: string): string {
  const d = new Date(dateStr)
  return d.toLocaleDateString('en-IN', { year: '2-digit', month: 'short' })
}

export default function RollingReturnsChart({
  data,
  fundName,
  benchmarkName,
}: RollingReturnsChartProps) {
  const chartData = data.map((d) => ({
    label: formatMonth(d.month),
    fund: parseFloat((d.fund * 100).toFixed(2)),
    benchmark: parseFloat((d.benchmark * 100).toFixed(2)),
  }))

  // Thin to at most 72 points so the chart stays readable
  const step = Math.max(1, Math.ceil(chartData.length / 72))
  const display = step > 1 ? chartData.filter((_, i) => i % step === 0) : chartData

  return (
    <div className="bg-white rounded-xl border border-gray-200 p-4 shadow-sm">
      <h3 className="text-sm font-semibold text-gray-700 mb-4">Rolling 12-Month Returns</h3>
      <ResponsiveContainer width="100%" height={280}>
        <LineChart data={display} margin={{ top: 5, right: 20, left: 0, bottom: 5 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
          <XAxis
            dataKey="label"
            tick={{ fontSize: 11, fill: '#9ca3af' }}
            interval="preserveStartEnd"
          />
          <YAxis
            tickFormatter={(v) => `${v}%`}
            tick={{ fontSize: 11, fill: '#9ca3af' }}
          />
          <Tooltip formatter={(v: number) => [`${v}%`]} />
          <Legend />
          <Line
            type="monotone"
            dataKey="fund"
            name={fundName}
            stroke="#3b82f6"
            strokeWidth={2}
            dot={false}
          />
          <Line
            type="monotone"
            dataKey="benchmark"
            name={benchmarkName}
            stroke="#6b7280"
            strokeWidth={1.5}
            strokeDasharray="5 5"
            dot={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}
