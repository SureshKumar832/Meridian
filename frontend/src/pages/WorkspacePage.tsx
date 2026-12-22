import { useEffect, useState, useCallback, useRef } from 'react';
import { motion } from 'framer-motion';
import {
  ArrowLeft,
  Check,
  Square,
  AlertTriangle,
  RefreshCw,
} from 'lucide-react';
import { api } from '../services/api';
import type {
  AgentEvent,
  ReportData,
  ResearchSessionDetail,
  SourceItem,
} from '../types/research';
import { AgentPipeline } from '../components/AgentPipeline';
import { AnalyticsCharts } from '../components/AnalyticsCharts';
import { DepthBadge, StatusBadge } from '../components/Badges';
import { ReportViewer } from '../components/ReportViewer';
import { SourceExplorer } from '../components/SourceExplorer';

interface WorkspacePageProps {
  researchId: string;
  onBack: () => void;
  onSessionMutated: () => void;
}

type TabKey = 'live' | 'report' | 'sources';

export function WorkspacePage({
  researchId,
  onBack,
  onSessionMutated,
}: WorkspacePageProps) {
  const [session, setSession] = useState<ResearchSessionDetail | null>(null);
  const [events, setEvents] = useState<AgentEvent[]>([]);
  const [sources, setSources] = useState<SourceItem[]>([]);
  const [report, setReport] = useState<ReportData | null>(null);
  const [activeTab, setActiveTab] = useState<TabKey>('live');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const timelineEndRef = useRef<HTMLDivElement>(null);

  const loadAll = useCallback(async () => {
    try {
      const [detail, progress, srcList] = await Promise.all([
        api.getSession(researchId),
        api.getProgress(researchId),
        api.getSources(researchId),
      ]);
      setSession(detail);
      setEvents(progress.events);
      setSources(srcList);
      if (detail.has_report) {
        try {
          const rpt = await api.getReport(researchId);
          setReport(rpt);
        } catch {
          // still assembling
        }
      }
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load session.');
    } finally {
      setLoading(false);
    }
  }, [researchId]);

  useEffect(() => {
    setLoading(true);
    setReport(null);
    setActiveTab('live');
    void loadAll();
  }, [researchId, loadAll]);

  useEffect(() => {
    if (!session) return;
    if (['completed', 'failed', 'cancelled'].includes(session.status)) return;

    const unsubscribe = api.subscribeStream(
      researchId,
      (ev) => {
        setEvents((prev) => {
          if (ev.id > 0 && prev.some((p) => p.id === ev.id)) return prev;
          return [...prev, ev];
        });
        setSession((prev) =>
          prev
            ? {
                ...prev,
                current_agent: ev.agent,
                current_step_message: ev.message,
                progress_percent:
                  typeof ev.progress_percent === 'number'
                    ? Math.max(prev.progress_percent, ev.progress_percent)
                    : prev.progress_percent,
              }
            : prev
        );
        if (
          ['plan_created', 'sources_collected', 'verified', 'continue_research', 'completed'].includes(
            ev.event_type
          )
        ) {
          void loadAll();
        }
      },
      async () => {
        await loadAll();
        onSessionMutated();
      }
    );

    const poll = window.setInterval(() => {
      void loadAll();
    }, 6000);

    return () => {
      unsubscribe();
      window.clearInterval(poll);
    };
  }, [researchId, session?.status, loadAll, onSessionMutated]);

  useEffect(() => {
    if (session?.status === 'completed' && report && activeTab === 'live') {
      setActiveTab('report');
    }
  }, [session?.status, report]);

  useEffect(() => {
    timelineEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }, [events.length]);

  const handleCancel = async () => {
    setCancelling(true);
    try {
      await api.cancelResearch(researchId);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to cancel session.');
    } finally {
      setCancelling(false);
    }
  };

  if (loading && !session) {
    return (
      <div className="space-y-4">
        <div className="h-5 w-28 animate-pulse rounded bg-[#EFEFEB] dark:bg-[#1A1A1A]" />
        <div className="h-24 animate-pulse rounded-xl bg-[#EFEFEB] dark:bg-[#1A1A1A]" />
        <div className="h-72 animate-pulse rounded-xl bg-[#EFEFEB] dark:bg-[#1A1A1A]" />
      </div>
    );
  }

  if (error && !session) {
    return (
      <div className="panel p-10 text-center">
        <p className="text-[13px] text-rose-600">{error}</p>
        <button onClick={onBack} className="btn-ghost mt-4">
          Back to Overview
        </button>
      </div>
    );
  }

  if (!session) return null;

  const isRunning = session.status === 'running' || session.status === 'queued';
  const totalTokens = session.prompt_tokens_used + session.completion_tokens_used;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0 max-w-3xl">
          <button
            onClick={onBack}
            className="inline-flex items-center gap-1.5 text-[12px] font-medium text-[#7A7A72] hover:text-[#121210] dark:hover:text-white transition-colors"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            All dossiers
          </button>

          <h1 className="mt-3 font-display text-[24px] font-semibold leading-[1.2] tracking-[-0.03em] text-[#121210] sm:text-[30px] dark:text-[#F5F5F0]">
            {session.query}
          </h1>

          <div className="mt-3 flex flex-wrap items-center gap-x-3.5 gap-y-1.5 text-[12px]">
            <StatusBadge status={session.status} />
            <DepthBadge depth={session.depth} />
            <span className="font-mono text-[11px] text-[#7A7A72] tabular">
              Iter {session.iteration_count}/{session.max_iterations}
            </span>
            <span className="font-mono text-[11px] text-[#7A7A72] tabular">
              {sources.length} sources
            </span>
            <span className="font-mono text-[11px] text-[#7A7A72] tabular">
              {totalTokens.toLocaleString()} tokens
            </span>
            {session.scope && (
              <span className="truncate max-w-xs text-[11.5px] text-[#8E8E86]">
                · {session.scope}
              </span>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <button onClick={() => void loadAll()} className="btn-ghost">
            <RefreshCw className="h-3.5 w-3.5" />
            Sync
          </button>
          {isRunning && (
            <button
              onClick={handleCancel}
              disabled={cancelling}
              className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/35 bg-rose-500/[0.08] px-3 py-1.5 text-[12.5px] font-medium text-rose-700 hover:bg-rose-500/15 dark:text-rose-300 disabled:opacity-60"
            >
              <Square className="h-3 w-3 fill-current" />
              {cancelling ? 'Stopping...' : 'Stop'}
            </button>
          )}
        </div>
      </div>

      {/* Sleek Stepper Track */}
      <div className="panel p-5 space-y-4">
        <AgentPipeline currentAgent={session.current_agent} status={session.status} />
        <div className="space-y-1.5 pt-1">
          <div className="flex items-center justify-between text-[12px]">
            <span className="truncate text-[#5C5C55] dark:text-[#A4A49C]">
              {session.current_step_message || 'Initializing workflow...'}
            </span>
            <span className="ml-3 font-mono text-[11px] font-semibold text-[#121210] dark:text-[#F2F2EE] tabular">
              {session.progress_percent}%
            </span>
          </div>
          <div className="h-1 w-full overflow-hidden rounded-full bg-[#EFEFEB] dark:bg-[#242424]">
            <motion.div
              initial={false}
              animate={{ width: `${session.progress_percent}%` }}
              transition={{ ease: 'easeOut', duration: 0.4 }}
              className={`h-full rounded-full ${
                session.status === 'failed'
                  ? 'bg-rose-500'
                  : session.status === 'completed'
                  ? 'bg-emerald-600 dark:bg-emerald-400'
                  : 'bg-[#E5482B] dark:bg-[#F25C3E]'
              }`}
            />
          </div>
        </div>
      </div>

      {session.error_message && (
        <div className="flex items-start gap-2.5 rounded-xl border border-rose-500/30 bg-rose-500/[0.07] p-4 text-[12.5px] text-rose-700 dark:text-rose-200">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-500" />
          <p className="leading-relaxed">{session.error_message}</p>
        </div>
      )}

      {/* Clean Underline Tabs */}
      <div className="flex items-center gap-6 border-b border-[#E3E3DD] dark:border-[#242424]">
        {(
          [
            { id: 'live', label: 'Execution Log' },
            { id: 'report', label: report ? 'Report' : 'Report (Pending)' },
            { id: 'sources', label: `Sources (${sources.length})` },
          ] as Array<{ id: TabKey; label: string }>
        ).map((tab) => {
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={`relative pb-3 text-[13px] font-medium transition-colors ${
                active
                  ? 'text-[#121210] dark:text-white'
                  : 'text-[#7A7A72] hover:text-[#121210] dark:text-[#8E8E86] dark:hover:text-[#F2F2EE]'
              }`}
            >
              {tab.label}
              {active && (
                <motion.div
                  layoutId="workspace-underline"
                  className="absolute inset-x-0 bottom-[-1px] h-[2px] bg-[#E5482B] dark:bg-[#F25C3E]"
                />
              )}
            </button>
          );
        })}
      </div>

      {/* Live Console + Research Brief */}
      {activeTab === 'live' && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1.35fr_1fr]">
          <div className="panel flex flex-col overflow-hidden">
            <div className="flex items-center justify-between border-b border-[#EFEFEB] px-4 py-3 dark:border-[#242424]">
              <h2 className="text-[12.5px] font-semibold text-[#121210] dark:text-[#F2F2EE]">
                Activity Stream
              </h2>
              <span className="font-mono text-[11px] text-[#8E8E86] tabular">
                {events.length} events
              </span>
            </div>
            <div className="max-h-[480px] divide-y divide-[#F2F2EE] overflow-y-auto px-4 dark:divide-[#1E1E1E]">
              {events.length === 0 ? (
                <p className="py-10 text-center text-[12.5px] text-[#8E8E86]">
                  Waiting for first agent event...
                </p>
              ) : (
                events.map((ev) => (
                  <div key={ev.id} className="flex items-start gap-3 py-3 text-[12.5px]">
                    <span className="w-16 shrink-0 pt-0.5 font-mono text-[10px] text-[#8E8E86] tabular">
                      {new Date(ev.created_at).toLocaleTimeString([], {
                        hour12: false,
                        hour: '2-digit',
                        minute: '2-digit',
                        second: '2-digit',
                      })}
                    </span>
                    <span className="w-20 shrink-0 truncate font-mono text-[10.5px] font-semibold uppercase tracking-wide text-[#E5482B] dark:text-[#FF856B]">
                      {ev.agent.replace('_', ' ')}
                    </span>
                    <p className="min-w-0 flex-1 leading-relaxed text-[#2F2F2B] dark:text-[#D0D0C8]">
                      {ev.message}
                    </p>
                  </div>
                ))
              )}
              <div ref={timelineEndRef} />
            </div>
          </div>

          <div className="space-y-5">
            <AnalyticsCharts findings={session.findings} sources={sources} />

            <div className="panel p-5">
              <h2 className="text-[13px] font-semibold text-[#121210] dark:text-[#F2F2EE]">
                Research Plan
              </h2>
              {session.research_plan ? (
                <div className="mt-3 space-y-3">
                  <div className="flex flex-wrap gap-1.5">
                    {session.research_plan.subtopics.map((topic) => (
                      <span
                        key={topic}
                        className="rounded border border-[#E3E3DD] bg-[#F6F6F3] px-2 py-0.5 text-[11px] text-[#4E4E48] dark:border-[#2C2C2C] dark:bg-[#1E1E1E] dark:text-[#B4B4AC]"
                      >
                        {topic}
                      </span>
                    ))}
                  </div>
                  <ul className="space-y-2 pt-1">
                    {session.research_plan.research_questions.map((q) => {
                      const done = session.completed_questions.includes(q);
                      return (
                        <li key={q} className="flex items-start gap-2.5 text-[12.5px]">
                          <span
                            className={`mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded border ${
                              done
                                ? 'border-[#121210] bg-[#121210] text-white dark:border-[#F2F2EE] dark:bg-[#F2F2EE] dark:text-[#0D0D0D]'
                                : 'border-[#D4D4CC] dark:border-[#343430]'
                            }`}
                          >
                            {done && <Check className="h-2.5 w-2.5 stroke-[3]" />}
                          </span>
                          <span
                            className={
                              done
                                ? 'text-[#2F2F2B] dark:text-[#D5D5CD]'
                                : 'text-[#7A7A72] dark:text-[#8E8E86]'
                            }
                          >
                            {q}
                          </span>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              ) : (
                <p className="mt-2.5 text-[12.5px] text-[#8E8E86]">
                  Planner is breaking down your question...
                </p>
              )}
            </div>

            <div className="panel grid grid-cols-3 divide-x divide-[#EFEFEB] py-3.5 text-center dark:divide-[#242424]">
              <div>
                <p className="font-display text-[19px] font-semibold text-[#121210] dark:text-white tabular">
                  {session.search_request_count}
                </p>
                <p className="text-[11px] text-[#8E8E86]">Searches</p>
              </div>
              <div>
                <p className="font-display text-[19px] font-semibold text-[#121210] dark:text-white tabular">
                  {session.llm_call_count}
                </p>
                <p className="text-[11px] text-[#8E8E86]">LLM calls</p>
              </div>
              <div>
                <p className="font-display text-[19px] font-semibold text-emerald-700 dark:text-emerald-400 tabular">
                  {session.verified_claims.length}
                </p>
                <p className="text-[11px] text-[#8E8E86]">Verified</p>
              </div>
            </div>
          </div>
        </div>
      )}

      {activeTab === 'report' &&
        (report ? (
          <ReportViewer report={report} sources={sources} researchId={researchId} />
        ) : (
          <div className="panel p-14 text-center text-[13px] text-[#7A7A72]">
            {isRunning
              ? 'Synthesizing sections once research and verification wrap up.'
              : 'No completed report for this session.'}
          </div>
        ))}

      {activeTab === 'sources' && <SourceExplorer sources={sources} />}
    </div>
  );
}
