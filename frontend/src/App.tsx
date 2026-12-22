import { useCallback, useEffect, useState } from 'react';
import { Home, Plus, Search, Sliders, Sun, Moon, Menu, X } from 'lucide-react';
import { api } from './services/api';
import type { DashboardStats, ResearchDepth, ResearchSessionSummary } from './types/research';
import { useTheme } from './hooks/useTheme';
import { DashboardPage } from './pages/DashboardPage';
import { WorkspacePage } from './pages/WorkspacePage';
import { ResearchComposer } from './components/ResearchComposer';
import { SettingsModal } from './components/SettingsModal';

type View = { kind: 'dashboard' } | { kind: 'new' } | { kind: 'session'; id: string };

function readInitialView(): View {
  const hash = window.location.hash.replace('#', '');
  if (hash.startsWith('/session/')) {
    return { kind: 'session', id: hash.slice('/session/'.length) };
  }
  if (hash === '/new') return { kind: 'new' };
  return { kind: 'dashboard' };
}

function BrandMark() {
  return (
    <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" aria-hidden="true">
      <rect x="2" y="2" width="20" height="20" rx="5" className="fill-[#121210] dark:fill-[#F2F2EE]" />
      <path
        d="M7 16.5V8l5 5 5-5v8.5"
        stroke="#E5482B"
        strokeWidth="2.2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function App() {
  const { theme, toggleTheme } = useTheme();
  const [view, setView] = useState<View>(readInitialView);
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [sessions, setSessions] = useState<ResearchSessionSummary[]>([]);
  const [searchQuery, setSearchQuery] = useState('');
  const [loadingSessions, setLoadingSessions] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const navigate = useCallback((next: View) => {
    setView(next);
    setMobileMenuOpen(false);
    if (next.kind === 'dashboard') window.location.hash = '/';
    else if (next.kind === 'new') window.location.hash = '/new';
    else window.location.hash = `/session/${next.id}`;
  }, []);

  const refreshData = useCallback(
    async (q?: string) => {
      try {
        const [st, list] = await Promise.all([
          api.getStats(),
          api.listSessions(q ?? searchQuery),
        ]);
        setStats(st);
        setSessions(list);
      } catch {
        // backend may still be starting
      } finally {
        setLoadingSessions(false);
      }
    },
    [searchQuery]
  );

  useEffect(() => {
    void refreshData();
  }, [refreshData]);

  useEffect(() => {
    const onHash = () => setView(readInitialView());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  const handleStartResearch = async (payload: {
    query: string;
    depth: ResearchDepth;
    scope?: string;
  }) => {
    setSubmitting(true);
    setSubmitError(null);
    try {
      const res = await api.startResearch(payload);
      await refreshData();
      navigate({ kind: 'session', id: res.research_id });
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'Failed to start research.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleDeleteSession = async (id: string) => {
    try {
      await api.deleteSession(id);
      if (view.kind === 'session' && view.id === id) {
        navigate({ kind: 'dashboard' });
      }
      await refreshData();
    } catch {
      // ignore
    }
  };

  const sidebar = (
    <div className="flex h-full flex-col px-3 py-4">
      <button
        onClick={() => navigate({ kind: 'dashboard' })}
        className="flex items-center gap-2.5 px-2 text-left"
      >
        <BrandMark />
        <span className="font-display text-[15px] font-semibold tracking-[-0.02em] text-[#121210] dark:text-[#F2F2EE]">
          Meridian
        </span>
      </button>

      <div className="mt-4 space-y-1">
        <button
          onClick={() => navigate({ kind: 'new' })}
          className="flex w-full items-center gap-2 rounded-lg bg-[#121210] px-2.5 py-2 text-[12.5px] font-medium text-white hover:bg-[#2A2A26] dark:bg-[#F2F2EE] dark:text-[#0D0D0D] dark:hover:bg-white transition-colors"
        >
          <Plus className="h-3.5 w-3.5 stroke-[2.2]" />
          New research
        </button>
        <button
          onClick={() => navigate({ kind: 'dashboard' })}
          className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-[12.5px] font-medium transition-colors ${
            view.kind === 'dashboard'
              ? 'bg-[#EFEFEB] text-[#121210] dark:bg-[#1F1F1F] dark:text-white'
              : 'text-[#66665F] hover:bg-[#EFEFEB]/70 hover:text-[#121210] dark:text-[#8E8E86] dark:hover:bg-[#1B1B1B] dark:hover:text-[#F2F2EE]'
          }`}
        >
          <Home className="h-3.5 w-3.5" />
          Overview
        </button>
      </div>

      <div className="relative mt-4">
        <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#9A9A92]" />
        <input
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          placeholder="Search dossiers..."
          className="w-full rounded-lg border border-[#E3E3DD] bg-[#F6F6F3] py-1.5 pl-8 pr-2.5 text-[12px] text-[#121210] placeholder:text-[#9A9A92] focus:border-[#121210]/30 focus:outline-none dark:border-[#262626] dark:bg-[#181818] dark:text-[#F2F2EE] dark:focus:border-[#444440]"
        />
      </div>

      <div className="mt-4 flex-1 overflow-y-auto space-y-0.5 pr-0.5">
        <p className="px-2 pb-1.5 text-[10.5px] font-medium text-[#9A9A92]">History</p>
        {sessions.slice(0, 16).map((s) => {
          const active = view.kind === 'session' && view.id === s.research_id;
          const dotColor =
            s.status === 'completed'
              ? 'bg-emerald-600 dark:bg-emerald-400'
              : s.status === 'running'
              ? 'bg-[#E5482B]'
              : s.status === 'failed'
              ? 'bg-rose-500'
              : 'bg-[#9A9A92]';
          return (
            <button
              key={s.research_id}
              onClick={() => navigate({ kind: 'session', id: s.research_id })}
              className={`group flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-[12px] transition-colors ${
                active
                  ? 'bg-[#EFEFEB] font-medium text-[#121210] dark:bg-[#1F1F1F] dark:text-white'
                  : 'text-[#5C5C55] hover:bg-[#EFEFEB]/60 hover:text-[#121210] dark:text-[#96968E] dark:hover:bg-[#1A1A1A] dark:hover:text-[#F2F2EE]'
              }`}
            >
              <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${dotColor}`} />
              <span className="truncate flex-1">{s.query}</span>
            </button>
          );
        })}
        {sessions.length === 0 && (
          <p className="px-2 py-2 text-[11.5px] text-[#9A9A92]">No sessions yet</p>
        )}
      </div>

      <div className="mt-3 flex items-center justify-between border-t border-[#E3E3DD] pt-3 dark:border-[#222222]">
        <button
          onClick={() => setSettingsOpen(true)}
          className="inline-flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-[12px] text-[#66665F] hover:bg-[#EFEFEB] hover:text-[#121210] dark:text-[#8E8E86] dark:hover:bg-[#1E1E1E] dark:hover:text-white transition-colors"
        >
          <Sliders className="h-3.5 w-3.5" />
          Config
        </button>
        <button
          onClick={toggleTheme}
          className="rounded-lg p-1.5 text-[#66665F] hover:bg-[#EFEFEB] hover:text-[#121210] dark:text-[#8E8E86] dark:hover:bg-[#1E1E1E] dark:hover:text-white transition-colors"
          title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} mode`}
        >
          {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen">
      {/* Desktop Sidebar */}
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 border-r border-[#E3E3DD] bg-[#FAF9F6] lg:block dark:border-[#202020] dark:bg-[#111111]">
        {sidebar}
      </aside>

      {/* Mobile Drawer */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="h-full w-64 border-r border-[#E3E3DD] bg-[#FAF9F6] dark:border-[#222222] dark:bg-[#111111]">
            <div className="flex justify-end px-2 pt-2">
              <button
                onClick={() => setMobileMenuOpen(false)}
                className="rounded-lg p-1.5 text-[#7A7A72]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            {sidebar}
          </div>
          <div onClick={() => setMobileMenuOpen(false)} className="flex-1 bg-black/45" />
        </div>
      )}

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Mobile Bar */}
        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-[#E3E3DD] bg-[#F6F6F3]/95 px-4 py-3 backdrop-blur-sm lg:hidden dark:border-[#202020] dark:bg-[#0D0D0D]/95">
          <button
            onClick={() => setMobileMenuOpen(true)}
            className="rounded-lg p-1.5 text-[#3D3D38] dark:text-[#D0D0C8]"
          >
            <Menu className="h-5 w-5" />
          </button>
          <span className="flex items-center gap-2 font-display text-[15px] font-semibold">
            <BrandMark />
            Meridian
          </span>
          <button
            onClick={toggleTheme}
            className="rounded-lg p-1.5 text-[#3D3D38] dark:text-[#D0D0C8]"
          >
            {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
        </header>

        <main className="mx-auto w-full max-w-5xl flex-1 px-5 py-8 sm:px-8 sm:py-10">
          {view.kind === 'dashboard' && (
            <DashboardPage
              stats={stats}
              sessions={sessions}
              loading={loadingSessions}
              searchQuery={searchQuery}
              submitting={submitting}
              submitError={submitError}
              onStartResearch={handleStartResearch}
              onSelectSession={(id) => navigate({ kind: 'session', id })}
              onDeleteSession={handleDeleteSession}
            />
          )}

          {view.kind === 'new' && (
            <div className="mx-auto max-w-3xl space-y-6 pt-4 sm:pt-8">
              <div>
                <h1 className="font-display text-[30px] font-semibold leading-[1.1] tracking-[-0.03em] text-[#121210] sm:text-[38px] dark:text-[#F5F5F0]">
                  New investigation
                </h1>
                <p className="mt-2 text-[14.5px] text-[#66665F] dark:text-[#96968E]">
                  Describe your topic, pick a research depth, and let the agent team gather and
                  verify evidence.
                </p>
              </div>
              <ResearchComposer
                stats={stats}
                submitting={submitting}
                error={submitError}
                onSubmit={handleStartResearch}
              />
            </div>
          )}

          {view.kind === 'session' && (
            <WorkspacePage
              researchId={view.id}
              onBack={() => navigate({ kind: 'dashboard' })}
              onSessionMutated={() => void refreshData()}
            />
          )}
        </main>
      </div>

      <SettingsModal open={settingsOpen} stats={stats} onClose={() => setSettingsOpen(false)} />
    </div>
  );
}

export default App;
