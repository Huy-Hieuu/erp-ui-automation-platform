import { useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { axisCeiling, labelStride, niceScale } from '../lib/chart'
import { formatNumber } from '../lib/format'
import './Charts.css'

export interface ChartSeries {
  label: string
  /** Any CSS color, normally a token such as var(--chart-1). */
  color: string
}

export interface ChartColumn {
  key: string
  /** Axis label (short). */
  label: string
  /** Tooltip heading (long). */
  title: string
  /** One value per series, stacked bottom-up in series order. */
  values: number[]
}

interface ColumnChartProps {
  label: string
  columns: ChartColumn[]
  series: ChartSeries[]
  height?: number
  /** Optional line drawn over the columns, e.g. submissions over decisions. */
  line?: ChartSeries & { values: number[] }
  /** Vertical rules before the given column index (thresholds on a histogram). */
  markers?: { before: number; label: string }[]
  /** Cap the axis when one column dwarfs the rest and draw that column as broken. */
  breakTall?: boolean
  footer?: ReactNode
}

const PAD = { top: 18, right: 4, bottom: 26, left: 34 }

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null)
  const [width, setWidth] = useState(0)
  useLayoutEffect(() => {
    const element = ref.current
    if (!element) return
    setWidth(element.clientWidth)
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(([entry]) => setWidth(Math.round(entry?.contentRect.width ?? 0)))
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  return [ref, width] as const
}

export function ColumnChart({ label, columns, series, height = 220, line, markers = [], breakTall = false }: ColumnChartProps) {
  const [ref, width] = useWidth<HTMLDivElement>()
  const [hover, setHover] = useState<number | null>(null)

  const totals = columns.map((column) => column.values.reduce((sum, value) => sum + value, 0))
  const { ceiling, broken } = breakTall ? axisCeiling(totals) : { ceiling: Math.max(0, ...totals), broken: null }
  const scale = niceScale(Math.max(ceiling, ...(line?.values ?? [0])))

  const plotWidth = Math.max(0, width - PAD.left - PAD.right)
  const plotHeight = height - PAD.top - PAD.bottom
  const band = columns.length > 0 ? plotWidth / columns.length : 0
  const barWidth = Math.max(4, Math.min(band * 0.64, 30))
  const y = (value: number) => PAD.top + plotHeight - (Math.min(value, scale.max) / scale.max) * plotHeight
  const x = (index: number) => PAD.left + band * index + band / 2
  const stride = labelStride(columns.length, plotWidth)
  const hovered = hover === null ? undefined : columns[hover]

  return (
    <figure className="chart" aria-label={label}>
      <div ref={ref} className="chart-canvas" style={{ height }} onMouseLeave={() => setHover(null)}>
        {width > 0 && (
          <svg width={width} height={height} role="img" aria-label={label}>
            {scale.ticks.map((tick) => (
              <g key={tick} className="chart-grid">
                <line x1={PAD.left} x2={width - PAD.right} y1={y(tick)} y2={y(tick)} />
                <text x={PAD.left - 8} y={y(tick)} dy="0.32em" textAnchor="end">
                  {formatNumber(tick)}
                </text>
              </g>
            ))}

            {markers.map((marker) => {
              const mx = PAD.left + band * marker.before
              return (
                <g key={marker.before} className="chart-marker">
                  <line x1={mx} x2={mx} y1={PAD.top - 6} y2={PAD.top + plotHeight} />
                  <text x={mx + 4} y={PAD.top - 6} dy="0.7em">
                    {marker.label}
                  </text>
                </g>
              )
            })}

            {columns.map((column, index) => {
              let base = 0
              const isHover = hover === index
              const topSegment = column.values.findLastIndex((value) => value > 0)
              return (
                <g key={column.key} className={hover !== null && !isHover ? 'chart-col is-dim' : 'chart-col'}>
                  {column.values.map((value, s) => {
                    if (value <= 0) return null
                    // A hairline gap separates stacked segments.
                    const gap = s === topSegment ? 0 : 1.5
                    const top = y(base + value) + gap
                    const bottom = y(base)
                    base += value
                    return (
                      <rect
                        key={s}
                        x={x(index) - barWidth / 2}
                        y={top}
                        width={barWidth}
                        height={Math.max(1, bottom - top)}
                        rx={2}
                        fill={series[s]?.color}
                        className="chart-seg"
                      />
                    )
                  })}
                  {broken === index && (
                    <g className="chart-break">
                      <path
                        d={`M${x(index) - barWidth / 2 - 2} ${PAD.top + 14} l${barWidth + 4} -6 M${x(index) - barWidth / 2 - 2} ${PAD.top + 20} l${barWidth + 4} -6`}
                      />
                      <text x={x(index)} y={PAD.top - 6} textAnchor="middle">
                        {formatNumber(totals[index] ?? 0)}
                      </text>
                    </g>
                  )}
                  {index % stride === 0 && (
                    <text className="chart-x" x={x(index)} y={height - 8} textAnchor="middle">
                      {column.label}
                    </text>
                  )}
                  <rect
                    className="chart-hit"
                    x={PAD.left + band * index}
                    y={PAD.top}
                    width={band}
                    height={plotHeight}
                    onMouseEnter={() => setHover(index)}
                  />
                </g>
              )
            })}

            {line && columns.length > 1 && (
              <g className="chart-line" style={{ color: line.color }}>
                <polyline
                  points={line.values.map((value, index) => `${x(index)},${y(value)}`).join(' ')}
                  fill="none"
                  stroke="currentColor"
                />
                {line.values.map((value, index) => (
                  <circle key={index} cx={x(index)} cy={y(value)} r={hover === index ? 4 : 2.75} />
                ))}
              </g>
            )}
          </svg>
        )}
        {hovered && hover !== null && (
          <div
            className="chart-tip"
            style={{
              left: Math.min(Math.max(x(hover), 90), width - 90),
              top: Math.max(4, y(Math.max(totals[hover] ?? 0, line?.values[hover] ?? 0)) - 12),
            }}
            role="status"
          >
            <span className="chart-tip-title">{hovered.title}</span>
            {series.map((s, i) => (
              <span key={s.label} className="chart-tip-row">
                <span className="chart-swatch" style={{ background: s.color }} />
                {s.label}
                <strong>{formatNumber(hovered.values[i] ?? 0)}</strong>
              </span>
            ))}
            {line && (
              <span className="chart-tip-row">
                <span className="chart-swatch is-line" style={{ background: line.color }} />
                {line.label}
                <strong>{formatNumber(line.values[hover] ?? 0)}</strong>
              </span>
            )}
          </div>
        )}
      </div>
      <table className="visually-hidden">
        <caption>{label}</caption>
        <thead>
          <tr>
            <th scope="col">Period</th>
            {series.map((s) => (
              <th key={s.label} scope="col">
                {s.label}
              </th>
            ))}
            {line && <th scope="col">{line.label}</th>}
          </tr>
        </thead>
        <tbody>
          {columns.map((column, index) => (
            <tr key={column.key}>
              <th scope="row">{column.title}</th>
              {column.values.map((value, i) => (
                <td key={i}>{value}</td>
              ))}
              {line && <td>{line.values[index]}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  )
}

export function Legend({ items }: { items: (ChartSeries & { line?: boolean; value?: ReactNode })[] }) {
  return (
    <ul className="legend">
      {items.map((item) => (
        <li key={item.label}>
          <span className={item.line ? 'chart-swatch is-line' : 'chart-swatch'} style={{ background: item.color }} />
          {item.label}
          {item.value !== undefined && <strong>{item.value}</strong>}
        </li>
      ))}
    </ul>
  )
}

/** One horizontal 100% bar split into segments; used for outcome mixes. */
export function SplitBar({ parts, label }: { parts: (ChartSeries & { value: number })[]; label: string }) {
  const total = parts.reduce((sum, part) => sum + part.value, 0)
  return (
    <div className="split-bar" role="img" aria-label={`${label}: ${parts.map((p) => `${p.value} ${p.label}`).join(', ')}`}>
      {total === 0 ? (
        <span className="split-empty" />
      ) : (
        parts.map((part) =>
          part.value > 0 ? (
            <span
              key={part.label}
              className="split-seg"
              style={{ flexGrow: part.value, background: part.color }}
              title={`${part.label}: ${formatNumber(part.value)}`}
            />
          ) : null,
        )
      )}
    </div>
  )
}

/** Tiny trend line for KPI tiles. */
export function Sparkline({ values, label }: { values: number[]; label: string }) {
  const w = 120
  const h = 32
  const max = Math.max(1, ...values)
  const step = values.length > 1 ? w / (values.length - 1) : w
  const points = values.map((value, index) => `${(index * step).toFixed(1)},${(h - 3 - (value / max) * (h - 6)).toFixed(1)}`)
  return (
    <svg className="sparkline" viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" role="img" aria-label={label}>
      <polyline points={`0,${h} ${points.join(' ')} ${w},${h}`} className="sparkline-area" />
      <polyline points={points.join(' ')} className="sparkline-line" fill="none" />
    </svg>
  )
}
