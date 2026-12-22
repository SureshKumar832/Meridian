import { motion } from 'framer-motion';
import { Trash2, ArrowUpRight } from 'lucide-react';
import type { DashboardStats, ResearchDepth, ResearchSessionSummary } from '../types/research';
import { DepthBadge, StatusBadge } from '../components/Badges';
import { ResearchComposer } from '../components/ResearchComposer';

interface DashboardPageProps {
  stats: DashboardStats | null;
  sessions: ResearchSessionSummary[];
  loading: boolean;
  searchQuery: string;
  submitting: boolean;
  submitError: string | null;
  onStartResearch: (payload: {
    query: string;
    depth: ResearchDepth;
    scope?: string;
  }) => Promise<void>;
  onSelectSession: (id: string) => void;
  onDeleteSession: (id: string) => void;
}

export function DashboardPage({
  stats,
  sessions,
  loading,
  searchQuery,
  submitting,
  submitError,
  onStartResearch,
  onSelectSession,
  onDeleteSession,
}: DashboardPageProps) {
  return (
    <div className="space-y-10">
      {/* Front-and-center research launch area */}
      <section className="pt-2 sm:pt-6">
        <div className="mb-6 max-w-2xl">
          <h1 className="font-display text-[32px] font-semibold leading-[1.08] tracking-[-0.035em] text-[#121210] sm:text-[42px] dark:text-[#F5F5F0]">
            Deep research, verified &amp; cited.
          </h1>
          <p className="mt-2.5 text-[15px] leading-relaxed text-[#66665F] dark:text-[#96968E]">
            Plan multi-step investigations, cross-check live web sources, and export crisp
            Markdown or PDF reports—built for tight context budgets.
          </p>
        </div>

        <ResearchComposer
          stats={stats}
          submitting={submitting}
          error={submitError}
          onSubmit={onStartResearch}
        />
      </section>

      {/* Hairline horizontal telemetry strip (replaces generic 4 KPI boxes) */}
      <section className="flex flex-wrap items-center gap-x-8 gap-y-4 border-y border-[#E3E3DD] py-4 dark:border-[#242424]">
        <Metric label="Sessions" value={String(stats?.total_sessions ?? 0)} />
        <Divider />
        <Metric label="Reports" value={String(stats?.completed_sessions ?? 0)} />
        <Divider />
        <Metric label="Sources" value={String(stats?.total_sources_collected ?? 0)} />
        <Divider />
        <Metric
          label="Tokens tracked"
          value={stats ? stats.total_tokens_used.toLocaleString() : '0'}
        />
        <div className="ml-auto hidden items-center gap-2 text-[11.5px] text-[#7A7A72] md:flex">
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              stats?.llm_configured && stats?.search_configured
                ? 'bg-emerald-600 dark:bg-emerald-400'
                : 'bg-amber-500'
            }`}
          />
          <span className="font-mono">
            {stats?.llm_configured ? stats.configured_model : 'configure .env'}
          </span>
        </div>
      </section>

      {/* Recent Dossiers Bento Grid */}
      <section className="space-y-4">
        <div className="flex items-baseline justify-between">
          <h2 className="font-display text-[17px] font-semibold tracking-[-0.02em] text-[#121210] dark:text-[#F2F2EE]">
            {searchQuery.trim() ? `Matches for "${searchQuery}"` : 'Recent dossiers'}
          </h2>
          <span className="font-mono text-[11px] text-[#8E8E86] tabular">
            {sessions.length} total
          </span>
        </div>

        {loading ? (
          <div className="grid gap-3 md:grid-cols-2">
            {[1, 2, 3, 4].map((n) => (
              <div
                key={n}
                className="h-32 animate-pulse rounded-xl border border-[#E3E3DD] bg-[#EFEFEB]/60 dark:border-[#242424] dark:bg-[#171717]"
              />
            ))}
          </div>
        ) : sessions.length === 0 ? (
          <div className="panel-subtle px-6 py-12 text-center">
            <p className="text-[13.5px] font-medium text-[#3D3D38] dark:text-[#C8C8C0]">
              {searchQuery.trim() ? 'No dossiers match that search.' : 'No research dossiers yet.'}
            </p>
            <p className="mt-1 text-[12.5px] text-[#7A7A72]">
              {searchQuery.trim()
                ? 'Clear the filter to see all sessions.'
                : 'Pick an example prompt above or enter your own question to run the pipeline.'}
            </p>
          </div>
        ) : (
          <div className="grid gap-3 md:grid-cols-2">
            {sessions.map((s, idx) => (
              <motion.div
                key={s.research_id}
                initial={{ opacity: 0, y: 6 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: Math.min(idx * 0.03, 0.18) }}
                onClick={() => onSelectSession(s.research_id)}
                className="panel group flex cursor-pointer flex-col justify-between p-4 hover:border-[#121210]/30 dark:hover:border-[#42423D] transition-colors"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2.5">
                      <StatusBadge status={s.status} />
                      <DepthBadge depth={s.depth} />
                    </div>
                    <span className="font-mono text-[10.5px] text-[#8E8E86]">
                      {new Date(s.created_at).toLocaleDateString()}
                    </span>
                  </div>
                  <p className="mt-3 line-clamp-2 text-[14px] font-medium leading-snug text-[#121210] dark:text-[#F2F2EE]">
                    {s.query}
                  </p>
                </div>

                <div className="mt-4 flex items-center justify-between border-t border-[#EFEFEB] pt-3 dark:border-[#222222]">
                  <div className="flex items-center gap-3 font-mono text-[11px] text-[#7A7A72] tabular">
                    <span>{s.sources_count} src</span>
                    <span>
                      iter {s.iteration_count}/{s.max_iterations}
                    </span>
                    {s.word_count > 0 && <span>{s.word_count.toLocaleString()}w</span>}
                  </div>
                  <div className="flex items-center gap-1">
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        onDeleteSession(s.research_id);
                      }}
                      className="rounded-md p-1.5 text-[#9A9A92] opacity-100 sm:opacity-0 sm:group-hover:opacity-100 hover:bg-rose-500/10 hover:text-rose-600 transition-all"
                      title="Delete session"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                    <ArrowUpRight className="h-4 w-4 text-[#9A9A92] group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-[#E5482B] dark:group-hover:text-[#FF856B] transition-all" />
                  </div>
                </div>
              </motion.div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline gap-2">
      <span className="font-display text-[20px] font-semibold tracking-[-0.02em] text-[#121210] dark:text-[#F2F2EE] tabular">
        {value}
      </span>
      <span className="text-[12px] text-[#7A7A72]">{label}</span>
    </div>
  );
}

function Divider() {
  return <span className="hidden h-4 w-px bg-[#E3E3DD] sm:inline-block dark:bg-[#2A2A2A]" />;
}
