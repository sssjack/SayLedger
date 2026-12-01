import { useCallback, useEffect, useMemo, useState } from 'react'
import { api, type MonthlyReport } from '../api'
import { Chart, TOOLTIP_STYLE } from './Chart'
import { fmtMoney } from '../utils'
import { IconChevron, IconSpark } from '../icons'
import { Amount } from './Amount'

type Props = {
  /** 报表页当前查看的月份（YYYY-MM），切月时报告卡跟着切 */
  periodMonth: string
}

function currentMonth(): string {
  const now = new Date()
  const offset = now.getTimezoneOffset() * 60000
  return new Date(now.getTime() - offset).toISOString().slice(0, 7)
}

function shiftMonth(period: string, delta: number): string {
  const [year, month] = period.split('-').map(Number)
  const total = year * 12 + (month - 1) + delta
  return `${Math.floor(total / 12)}-${String((total % 12) + 1).padStart(2, '0')}`
}

function monthLabel(period: string): string {
  const [year, month] = period.split('-').map(Number)
  return `${year}年${month}月`
}

/**
 * AI 月度消费报告：数字由后端算好存库，AI 只写点评。
 * 每月最后一天 20:00 会自动生成并推送到微信，这里也能随时一键生成/重看。
 */
export function MonthlyReportCard({ periodMonth }: Props) {
  const [month, setMonth] = useState(periodMonth)
  const [report, setReport] = useState<MonthlyReport | null>(null)
  const [loading, setLoading] = useState(true)
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    setMonth(periodMonth)
  }, [periodMonth])

  const load = useCallback(async (target: string) => {
    setLoading(true)
    setError('')
    try {
      const data = await api.monthlyReport(target)
      setReport(data.report)
    } catch {
      setReport(null)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load(month)
  }, [load, month])

  const generate = useCallback(async () => {
    setGenerating(true)
    setError('')
    try {
      const data = await api.generateMonthlyReport(month)
      setReport(data.report)
    } catch (err) {
      setError(err instanceof Error ? err.message : '生成失败，稍后再试')
    } finally {
      setGenerating(false)
    }
  }, [month])

  const dailyOption = useMemo(() => {
    if (!report) return {}
    return {
      grid: { left: 8, right: 18, top: 24, bottom: 4, containLabel: true },
      tooltip: {
        ...TOOLTIP_STYLE,
        trigger: 'axis',
        axisPointer: { type: 'line', lineStyle: { color: '#d5d9e2', type: 'dashed' } },
        formatter: (params: { axisValue: string; value: number }[]) =>
          `${params[0].axisValue}日&nbsp;&nbsp;<b>¥${fmtMoney(Number(params[0].value))}</b>`,
      },
      xAxis: {
        type: 'category',
        data: report.daily.map((d) => d.date.slice(8)),
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: '#b0b7c6', fontSize: 10, interval: Math.max(0, Math.floor(report.daily.length / 7) - 1) },
      },
      yAxis: { type: 'value', show: false, splitLine: { show: false } },
      series: [
        {
          type: 'line',
          data: report.daily.map((d) => d.value),
          smooth: 0.2,
          showSymbol: false,
          lineStyle: { width: 2, color: '#4f46e5' },
          itemStyle: { color: '#4f46e5' },
          areaStyle: {
            color: {
              type: 'linear',
              x: 0, y: 0, x2: 0, y2: 1,
              colorStops: [
                { offset: 0, color: 'rgba(79,70,229,.18)' },
                { offset: 1, color: 'rgba(79,70,229,0)' },
              ],
            },
          },
        },
      ],
    }
  }, [report])

  const isCurrentMonth = month >= currentMonth()

  return (
    <div className="card overflow-hidden">
      <div className="p-4">
        <div className="flex items-center gap-2.5">
          <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-indigo-500 to-violet-500 text-white">
            <IconSpark width={13} height={13} />
          </span>
          <span className="text-[12px] font-medium text-ink-700">AI 月度消费报告</span>
          <div className="ml-auto flex items-center gap-1">
            <button
              onClick={() => setMonth(shiftMonth(month, -1))}
              className="flex h-6 w-6 items-center justify-center rounded-full text-ink-500 hover:bg-ink-50"
              aria-label="上个月"
            >
              <IconChevron width={14} height={14} className="rotate-180" />
            </button>
            <span className="min-w-[74px] text-center text-[12px] font-medium text-ink-800">{monthLabel(month)}</span>
            <button
              onClick={() => setMonth(shiftMonth(month, 1))}
              disabled={isCurrentMonth}
              className="flex h-6 w-6 items-center justify-center rounded-full text-ink-500 hover:bg-ink-50 disabled:opacity-30"
              aria-label="下个月"
            >
              <IconChevron width={14} height={14} />
            </button>
          </div>
        </div>

        <div className="mt-2 flex items-center justify-between gap-2">
          <span className="text-[12px] leading-relaxed text-ink-500">
            每月最后一天 20:00 自动生成并推送到微信，也可随时手动生成。
          </span>
          <button
            onClick={() => void generate()}
            disabled={generating}
            className="shrink-0 rounded-full bg-accent-600 px-3 py-1.5 text-[12px] font-medium text-white hover:bg-accent-700 disabled:opacity-50"
          >
            {generating ? '生成中…' : report ? '重新生成' : '一键生成'}
          </button>
        </div>

        {error && <div className="mt-2 text-[12px] text-red-500">{error}</div>}

        {loading && (
          <div className="mt-3 space-y-1.5">
            <div className="h-2.5 w-2/3 animate-pulseSoft rounded bg-ink-100" />
            <div className="h-2.5 w-full animate-pulseSoft rounded bg-ink-100" />
            <div className="h-2.5 w-4/5 animate-pulseSoft rounded bg-ink-100" />
          </div>
        )}

        {!loading && !report && !error && (
          <div className="mt-2 text-[12px] leading-relaxed text-ink-500">
            {monthLabel(month)}的报告还没生成，点「一键生成」就好。
          </div>
        )}

        {!loading && report && (
          <div className="animate-rise">
            <div className="mt-3 grid grid-cols-2 gap-3">
              <div>
                <div className="text-[12px] text-ink-500">个人净支出</div>
                <Amount value={report.total} size={22} />
                {report.change_pct !== null && report.previous_count > 0 && (
                  <div className="mt-0.5 text-[12px] text-ink-500">
                    较上月
                    <span className={report.change_pct > 0 ? 'text-red-500' : 'text-emerald-600'}>
                      {report.change_pct > 0 ? ' +' : ' −'}
                      {Math.abs(report.change_pct)}%
                    </span>
                  </div>
                )}
                {report.previous_partial && (
                  <div className="mt-0.5 text-[12px] text-ink-400">上月从月中才开始记账，未做环比</div>
                )}
              </div>
              <div>
                <div className="text-[12px] text-ink-500">真实收入</div>
                <div className="text-emerald-600">
                  <Amount value={report.income} size={22} />
                </div>
                <div className="mt-0.5 text-[12px] text-ink-500">
                  {report.count} 笔支出 · 日均 ¥{fmtMoney(report.average_per_day)}
                </div>
              </div>
            </div>

            <Chart option={dailyOption} height={96} />

            {report.categories.length > 0 && (
              <div className="mt-1 space-y-2">
                {report.categories.slice(0, 6).map((item) => {
                  const percent = (item.value / (report.total || 1)) * 100
                  return (
                    <div key={item.label}>
                      <div className="flex items-center justify-between text-[12px]">
                        <span className="text-ink-600">{item.label}</span>
                        <span className="text-ink-800">
                          <Amount value={item.value} size={12} />
                          <span className="ml-1 text-ink-400">{percent.toFixed(1)}%</span>
                        </span>
                      </div>
                      <div className="mt-1 h-1 overflow-hidden rounded-full bg-ink-100">
                        <div
                          className="h-full rounded-full bg-accent-500 transition-all duration-500"
                          style={{ width: `${Math.max(percent, 3)}%` }}
                        />
                      </div>
                    </div>
                  )
                })}
              </div>
            )}

            <div className="mt-3 grid grid-cols-2 gap-3 text-[12px]">
              <div className="rounded-xl bg-ink-50/70 px-3 py-2">
                <div className="text-ink-500">周末日均</div>
                <div className="mt-0.5 font-num text-[14px] font-medium text-ink-900">¥{fmtMoney(report.weekend.average)}</div>
              </div>
              <div className="rounded-xl bg-ink-50/70 px-3 py-2">
                <div className="text-ink-500">工作日日均</div>
                <div className="mt-0.5 font-num text-[14px] font-medium text-ink-900">¥{fmtMoney(report.weekday.average)}</div>
              </div>
            </div>

            {report.top_merchants.length > 0 && (
              <div className="mt-3">
                <div className="mb-1.5 text-[12px] text-ink-500">常去商户</div>
                <div className="flex flex-wrap gap-1.5">
                  {report.top_merchants.map((m) => (
                    <span key={m.label} className="flex items-center gap-1.5 rounded-full bg-ink-50 py-1 pl-2.5 pr-2 text-[12px]">
                      <span className="text-ink-600">{m.label}</span>
                      <span className="text-ink-400">{m.count}次</span>
                      <Amount value={m.value} size={12} className="text-ink-900" />
                    </span>
                  ))}
                </div>
              </div>
            )}

            <div className="mt-3 border-t border-ink-50 pt-3">
              <div className="text-[13px] font-medium leading-relaxed text-ink-900">{report.narrative.headline}</div>
              <ul className="mt-1.5 space-y-1">
                {report.narrative.points.map((point, index) => (
                  <li key={index} className="flex gap-1.5 text-[12px] leading-relaxed text-ink-600">
                    <span className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-ink-300" />
                    {point}
                  </li>
                ))}
              </ul>
              {report.narrative.tip && (
                <div className="mt-2 rounded-xl bg-indigo-50/70 px-2.5 py-2 text-[12px] leading-relaxed text-indigo-900">
                  {report.narrative.tip}
                </div>
              )}
              {!report.narrative.ai && (
                <div className="mt-1.5 text-[11px] text-ink-400">AI 暂不可用，以上点评由账单数据直接生成。</div>
              )}
            </div>

            {report.top_transactions.length > 0 && (
              <div className="mt-3 border-t border-ink-50 pt-3">
                <div className="mb-2 text-[12px] font-medium text-ink-700">最大几笔</div>
                <div className="space-y-2">
                  {report.top_transactions.slice(0, 5).map((tx, index) => (
                    <div key={index} className="flex items-center gap-2.5">
                      <span className="w-3 shrink-0 font-num text-[12px] text-ink-400">{index + 1}</span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-[13px] text-ink-800">{tx.merchant || tx.note || tx.category}</span>
                        <span className="text-[12px] text-ink-500">
                          {tx.category} · {tx.date.slice(5).replace('-', '/')}
                        </span>
                      </span>
                      <Amount value={tx.amount} size={12} className="font-medium text-ink-900" />
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="mt-3 text-[11px] text-ink-400">
              生成于 {report.generated_at.slice(0, 10)} {report.generated_at.slice(11, 16)} ·{' '}
              {report.source === 'auto' ? '月末自动推送' : '手动生成'}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
