import { ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip, Cell } from 'recharts';
import type { ResearchFinding, SourceItem } from '../types/research';

interface AnalyticsChartsProps {
  findings: ResearchFinding[];
  sources: SourceItem[];
}

export function AnalyticsCharts({ findings, sources }: AnalyticsChartsProps) {
  const verified = findings.filter((f) => f.verification_status === 'verified').length;
  const partial = findings.filter((f) => f.verification_status === 'partially_verified').length;
  const unverified = findings.filter((f) => f.verification_status === 'unverified').length;
  const disputed = findings.filter((f) => f.verification_status === 'contradicted').length;
  const primary = sources.filter((s) => s.source_tier === 'primary').length;
  const secondary = sources.length - primary;

  const data = [
    { name: 'Verified', value: verified, color: '#15803D' },
    { name: 'Partial', value: partial, color: '#52525B' },
    { name: 'Unverified', value: unverified, color: '#D97706' },
    { name: 'Disputed', value: disputed, color: '#E5482B' },
  ];

  const total = Math.max(1, findings.length);

  return (
    <div className="panel p-5">
      <div className="flex items-baseline justify-between">
        <h3 className="text-[13px] font-semibold text-[#121210] dark:text-[#F2F2EE]">
          Evidence Audit
        </h3>
        <span className="font-mono text-[11px] text-[#7A7A72] tabular">
          {findings.length} claims
        </span>
      </div>

      {/* Crisp stacked ratio bar */}
      <div className="mt-3 flex h-2 w-full overflow-hidden rounded-full bg-[#EFEFEB] dark:bg-[#222222]">
        {findings.length > 0 &&
          data.map((d) =>
            d.value > 0 ? (
              <div
                key={d.name}
                style={{ width: `${(d.value / total) * 100}%`, backgroundColor: d.color }}
                title={`${d.name}: ${d.value}`}
                className="h-full transition-all duration-300"
              />
            ) : null
          )}
      </div>

      <div className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1.5 text-[11.5px]">
        {data.map((d) => (
          <div key={d.name} className="flex items-center justify-between">
            <span className="flex items-center gap-1.5 text-[#66665F] dark:text-[#9A9A92]">
              <span className="h-2 w-2 rounded-full" style={{ backgroundColor: d.color }} />
              {d.name}
            </span>
            <span className="font-mono font-medium text-[#121210] dark:text-[#F2F2EE] tabular">
              {d.value}
            </span>
          </div>
        ))}
      </div>

      {findings.length > 0 && (
        <div className="mt-4 h-32 w-full border-t border-[#EFEFEB] pt-3 dark:border-[#242424]">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 4, right: 4, left: -28, bottom: 0 }}>
              <XAxis
                dataKey="name"
                tick={{ fontSize: 10.5, fill: '#8E8E86' }}
                axisLine={false}
                tickLine={false}
              />
              <YAxis
                allowDecimals={false}
                tick={{ fontSize: 10.5, fill: '#8E8E86' }}
                axisLine={false}
                tickLine={false}
              />
              <Tooltip
                cursor={{ fill: 'rgba(128,128,120,0.08)' }}
                contentStyle={{
                  backgroundColor: '#151515',
                  border: '1px solid #2A2A2A',
                  borderRadius: '8px',
                  fontSize: '12px',
                  color: '#F2F2EE',
                }}
              />
              <Bar dataKey="value" radius={[4, 4, 0, 0]} maxBarSize={28}>
                {data.map((entry) => (
                  <Cell key={entry.name} fill={entry.color} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      <div className="mt-3 flex items-center justify-between border-t border-[#EFEFEB] pt-3 text-[11.5px] text-[#66665F] dark:border-[#242424] dark:text-[#8E8E86]">
        <span>Source authority</span>
        <span className="font-mono tabular">
          {primary} primary · {secondary} secondary
        </span>
      </div>
    </div>
  );
}
