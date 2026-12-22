import { useState } from 'react';
import { motion } from 'framer-motion';
import { ArrowUp, SlidersHorizontal, AlertCircle } from 'lucide-react';
import type { DashboardStats, ResearchDepth } from '../types/research';

const STARTER_PROMPTS = [
  {
    label: "India's Healthcare AI (2020–2026)",
    query:
      "Analyze the impact of artificial intelligence on India's healthcare industry between 2020 and 2026. Cover market growth, major applications, government initiatives, challenges, opportunities, and future predictions.",
    scope: 'India, 2020–2026, clinical AI, diagnostics, ABDM & policy',
  },
  {
    label: 'Solid-State EV Battery Race',
    query:
      'Compare commercial progress in solid-state EV batteries across Japan, China, the US, and Europe from 2022 to 2026, covering energy density benchmarks, manufacturing bottlenecks, cost projections, and automaker timelines.',
    scope: 'EV traction batteries, OEM & Tier-1 announcements',
  },
  {
    label: 'Global AI Regulation in Finance',
    query:
      "Evaluate how the EU AI Act, US federal guidance, and India's AI governance framework affect enterprise deployment of generative AI in financial services.",
    scope: 'Banking, fintech, compliance & risk governance',
  },
];

const DEPTHS: Array<{ id: ResearchDepth; label: string; hint: string }> = [
  { id: 'quick', label: 'Quick', hint: '1 pass · ≤5 searches' },
  { id: 'standard', label: 'Standard', hint: '2 passes · ≤12 searches' },
  { id: 'deep', label: 'Deep', hint: '4 passes · ≤22 searches' },
];

interface ResearchComposerProps {
  stats: DashboardStats | null;
  submitting: boolean;
  error: string | null;
  compact?: boolean;
  onSubmit: (payload: { query: string; depth: ResearchDepth; scope?: string }) => Promise<void>;
}

export function ResearchComposer({
  stats,
  submitting,
  error,
  compact = false,
  onSubmit,
}: ResearchComposerProps) {
  const [query, setQuery] = useState('');
  const [scope, setScope] = useState('');
  const [depth, setDepth] = useState<ResearchDepth>('quick');
  const [showScope, setShowScope] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);

  const missingConfig = stats !== null && (!stats.llm_configured || !stats.search_configured);

  const submit = async () => {
    const cleaned = query.trim();
    if (cleaned.length < 10) {
      setValidationError('Enter a research question of at least 10 characters.');
      return;
    }
    setValidationError(null);
    await onSubmit({
      query: cleaned,
      depth,
      scope: scope.trim() || undefined,
    });
  };

  const handleFormSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await submit();
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
      e.preventDefault();
      void submit();
    }
  };

  const activeHint = DEPTHS.find((d) => d.id === depth)?.hint ?? '';

  return (
    <motion.form
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.25 }}
      onSubmit={handleFormSubmit}
      className="space-y-3"
    >
      {missingConfig && (
        <div className="flex items-start gap-2.5 rounded-xl border border-amber-500/35 bg-amber-500/[0.08] px-4 py-3 text-[12.5px] text-amber-900 dark:text-amber-200">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600 dark:text-amber-400" />
          <p className="leading-relaxed">
            <span className="font-semibold">API keys missing: </span>
            {!stats?.llm_configured && 'Set GROQ_API_KEY and GROQ_MODEL. '}
            {!stats?.search_configured && 'Set TAVILY_API_KEY. '}
            Update <code className="font-mono">.env</code> and restart the backend.
          </p>
        </div>
      )}

      {/* Command-bar style composer */}
      <div className="rounded-2xl border border-[#DFDFD8] bg-white shadow-composer transition-shadow focus-within:border-[#121210]/30 dark:border-[#2A2A2A] dark:bg-[#151515] dark:shadow-composer-dark dark:focus-within:border-[#4A4A44]">
        <textarea
          id="research-query"
          rows={compact ? 3 : 4}
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            if (validationError) setValidationError(null);
          }}
          onKeyDown={handleKeyDown}
          placeholder="What do you want to research? Ask a complex, multi-part question..."
          className="w-full resize-none bg-transparent px-5 pt-4 pb-2 text-[15px] leading-relaxed text-[#121210] placeholder:text-[#9A9A92] focus:outline-none dark:text-[#F2F2EE] dark:placeholder:text-[#5E5E58]"
        />

        {showScope && (
          <div className="px-5 pb-3">
            <input
              value={scope}
              onChange={(e) => setScope(e.target.value)}
              placeholder="Optional scope: region, years, sector, audience, or exclusions..."
              className="w-full rounded-lg border border-[#E3E3DD] bg-[#F6F6F3] px-3 py-2 text-[13px] text-[#121210] placeholder:text-[#8E8E86] focus:border-[#E5482B] focus:outline-none dark:border-[#2C2C2C] dark:bg-[#1C1C1C] dark:text-[#F2F2EE]"
            />
          </div>
        )}

        {/* Integrated Action Bar */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#EFEFEB] px-3.5 py-2.5 dark:border-[#222222]">
          <div className="flex flex-wrap items-center gap-2">
            {/* Segmented Depth Control */}
            <div className="inline-flex rounded-lg border border-[#E3E3DD] bg-[#F6F6F3] p-0.5 dark:border-[#2A2A2A] dark:bg-[#1C1C1C]">
              {DEPTHS.map((opt) => {
                const selected = depth === opt.id;
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setDepth(opt.id)}
                    className={`rounded-md px-2.5 py-1 text-[12px] font-medium transition-all ${
                      selected
                        ? 'bg-white text-[#121210] shadow-sm dark:bg-[#2E2E2E] dark:text-white'
                        : 'text-[#6E6E66] hover:text-[#121210] dark:text-[#8E8E86] dark:hover:text-[#F2F2EE]'
                    }`}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </div>

            <button
              type="button"
              onClick={() => setShowScope((v) => !v)}
              className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-[12px] font-medium transition-colors ${
                showScope || scope
                  ? 'bg-[#E5482B]/10 text-[#C8371C] dark:bg-[#F25C3E]/15 dark:text-[#FF856B]'
                  : 'text-[#6E6E66] hover:bg-[#EFEFEB] hover:text-[#121210] dark:text-[#8E8E86] dark:hover:bg-[#222222] dark:hover:text-[#F2F2EE]'
              }`}
            >
              <SlidersHorizontal className="h-3.5 w-3.5" />
              Scope
            </button>

            <span className="hidden font-mono text-[11px] text-[#9A9A92] md:inline">
              {activeHint}
            </span>
          </div>

          <div className="flex items-center gap-2.5">
            <span className="hidden items-center gap-1 text-[11px] text-[#9A9A92] sm:inline-flex">
              <span className="kbd">Ctrl</span>+<span className="kbd">↵</span>
            </span>
            <button
              type="submit"
              disabled={submitting}
              className="btn-accent !rounded-xl !px-3.5 !py-2 !text-[12.5px] !font-semibold"
              title="Start autonomous research"
            >
              {submitting ? (
                'Starting...'
              ) : (
                <>
                  Investigate
                  <ArrowUp className="h-3.5 w-3.5 rotate-45 stroke-[2.5]" />
                </>
              )}
            </button>
          </div>
        </div>
      </div>

      {(validationError || error) && (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/[0.08] px-3.5 py-2 text-[12.5px] text-rose-700 dark:text-rose-300">
          {validationError || error}
        </div>
      )}

      {/* Clean Starter Chips */}
      <div className="flex flex-wrap items-center gap-2 pt-0.5">
        <span className="text-[11.5px] text-[#8E8E86]">Try:</span>
        {STARTER_PROMPTS.map((ex) => (
          <button
            key={ex.label}
            type="button"
            onClick={() => {
              setQuery(ex.query);
              setScope(ex.scope);
              setShowScope(true);
              setValidationError(null);
            }}
            className="rounded-full border border-[#E3E3DD] bg-white px-3 py-1 text-[12px] text-[#4E4E48] hover:border-[#121210]/30 hover:text-[#121210] dark:border-[#282828] dark:bg-[#161616] dark:text-[#A4A49C] dark:hover:border-[#444440] dark:hover:text-[#F2F2EE] transition-colors"
          >
            {ex.label}
          </button>
        ))}
      </div>
    </motion.form>
  );
}
