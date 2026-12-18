import { useEffect, useRef } from 'react'
import * as echarts from 'echarts/core'
import { BarChart, CandlestickChart, LineChart } from 'echarts/charts'
import { DataZoomComponent, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

echarts.use([BarChart, CandlestickChart, LineChart, DataZoomComponent, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent, CanvasRenderer])

export const C = { accent: '#5b9dff', up: '#34d399', down: '#f87171', muted: '#8a94a6', line: '#1f293a', ink: '#e6eaf2', warn: '#fbbf24', grey: '#6b7688' }
export type Option = echarts.EChartsCoreOption

export const baseOption = {
  textStyle: { color: C.muted, fontFamily: 'Inter, system-ui, sans-serif', fontSize: 12 },
  tooltip: { trigger: 'axis', backgroundColor: '#161e2d', borderColor: C.line, textStyle: { color: C.ink, fontSize: 12 }, axisPointer: { lineStyle: { color: C.grey } } },
  animationDuration: 500,
}
export const axisX = { axisLine: { lineStyle: { color: C.line } }, axisTick: { show: false }, axisLabel: { color: C.muted } }
export const axisY = { splitLine: { lineStyle: { color: C.line } }, axisLabel: { color: C.muted }, axisLine: { show: false } }

export function Chart({ option, height }: { option: Option; height: number }) {
  const el = useRef<HTMLDivElement>(null)
  const chart = useRef<echarts.ECharts | null>(null)
  useEffect(() => {
    const c = echarts.init(el.current!)
    chart.current = c
    const ro = new ResizeObserver(() => c.resize())
    ro.observe(el.current!)
    return () => { ro.disconnect(); c.dispose(); chart.current = null }
  }, [])
  useEffect(() => { chart.current?.setOption({ ...baseOption, ...option }, true) }, [option])
  return <div ref={el} style={{ height, width: '100%' }} />
}
