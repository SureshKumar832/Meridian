import { useMemo, useState } from 'react';
import { ExternalLink, Search, ChevronDown, ChevronUp } from 'lucide-react';
import type { SourceItem } from '../types/research';
import { VerificationBadge } from './Badges';

export function SourceExplorer({ sources }: { sources: SourceItem[] }) {
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [tierFilter, setTierFilter] = useState<string>('all');
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return sources.filter((s) => {
      if (statusFilter !== 'all' && s.verification_status !== statusFilter) return false;
      if (tierFilter !== 'all' && s.source_tier !== tierFilter) return false;
      if (!q) return true;
      return (
        s.title.toLowerCase().includes(q) ||
        s.domain.toLowerCase().includes(q) ||
        s.source_code.toLowerCase().includes(q) ||
        (s.summary ?? '').toLowerCase().includes(q)
      );
    });
  }, [sources, search, statusFilter, tierFilter]);

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative flex-1 max-w-md">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#8E8E86]" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter by title, domain, or ID..."
            className="w-full rounded-lg border border-[#E3E3DD] bg-white py-2 pl-9 pr-3 text-[13px] text-[#121210] placeholder:text-[#9A9A92] focus:border-[#121210] focus:outline-none dark:border-[#2A2A2A] dark:bg-[#151515] dark:text-[#F2F2EE] dark:focus:border-[#555550]"
          />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-[#E3E3DD] bg-white px-2.5 py-2 text-[12px] text-[#3D3D38] focus:outline-none dark:border-[#2A2A2A] dark:bg-[#151515] dark:text-[#D0D0C8]"
          >
            <option value="all">All statuses</option>
            <option value="verified">Verified</option>
            <option value="partially_verified">Partial</option>
            <option value="unverified">Unverified</option>
            <option value="contradicted">Disputed</option>
            <option value="pending">Pending</option>
          </select>
          <select
            value={tierFilter}
            onChange={(e) => setTierFilter(e.target.value)}
            className="rounded-lg border border-[#E3E3DD] bg-white px-2.5 py-2 text-[12px] text-[#3D3D38] focus:outline-none dark:border-[#2A2A2A] dark:bg-[#151515] dark:text-[#D0D0C8]"
          >
            <option value="all">All tiers</option>
            <option value="primary">Primary</option>
            <option value="secondary">Secondary</option>
          </select>
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="panel p-12 text-center text-[13px] text-[#7A7A72]">
          {sources.length === 0
            ? 'Collected web sources will appear here during research.'
            : 'No sources match the active filters.'}
        </div>
      ) : (
        <div className="panel divide-y divide-[#EFEFEB] overflow-hidden dark:divide-[#242424]">
          {filtered.map((src) => {
            const isOpen = !!expanded[src.source_code];
            const initial = (src.domain || '?').slice(0, 1).toUpperCase();
            return (
              <div
                key={src.source_code}
                className="p-4 sm:px-5 transition-colors hover:bg-[#F6F6F3]/60 dark:hover:bg-[#1A1A1A]/60"
              >
                <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                  <div className="flex min-w-0 flex-1 items-start gap-3">
                    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-[#E3E3DD] bg-[#F6F6F3] font-display text-[13px] font-semibold text-[#3D3D38] dark:border-[#2E2E2E] dark:bg-[#1F1F1F] dark:text-[#D0D0C8]">
                      {initial}
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-[11px] font-semibold text-[#E5482B] dark:text-[#FF856B]">
                          {src.source_code}
                        </span>
                        <a
                          href={src.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-[14px] font-medium text-[#121210] hover:underline dark:text-[#F2F2EE]"
                        >
                          {src.title}
                        </a>
                      </div>
                      <div className="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-[11.5px] text-[#7A7A72]">
                        <span className="font-mono">{src.domain}</span>
                        <span>·</span>
                        <span className="capitalize">{src.source_tier}</span>
                        <span>·</span>
                        <span>{src.published_date || 'Undated'}</span>
                        {src.is_outdated_or_undated && (
                          <span className="text-amber-700 dark:text-amber-400">· Check date</span>
                        )}
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-3 pl-11 sm:pl-0 shrink-0">
                    <div className="hidden items-center gap-1.5 sm:flex" title="Relevance score">
                      <div className="h-1 w-14 overflow-hidden rounded-full bg-[#E3E3DD] dark:bg-[#2A2A2A]">
                        <div
                          className="h-full rounded-full bg-[#121210] dark:bg-[#F2F2EE]"
                          style={{ width: `${Math.round(src.relevance_score * 100)}%` }}
                        />
                      </div>
                      <span className="font-mono text-[10.5px] text-[#7A7A72] tabular">
                        {Math.round(src.relevance_score * 100)}
                      </span>
                    </div>
                    <VerificationBadge status={src.verification_status} />
                    <a
                      href={src.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="rounded-md p-1 text-[#7A7A72] hover:bg-[#EFEFEB] hover:text-[#121210] dark:hover:bg-[#242424] dark:hover:text-white"
                      title="Open original page"
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  </div>
                </div>

                {(src.summary || src.snippet) && (
                  <p className="mt-2.5 pl-11 text-[13px] leading-relaxed text-[#4E4E48] dark:text-[#AEAEA6]">
                    {src.summary || src.snippet}
                  </p>
                )}

                {(src.relevant_findings.length > 0 || src.verification_notes) && (
                  <div className="mt-2 pl-11">
                    <button
                      onClick={() =>
                        setExpanded((prev) => ({ ...prev, [src.source_code]: !isOpen }))
                      }
                      className="inline-flex items-center gap-1 text-[11.5px] font-medium text-[#66665F] hover:text-[#121210] dark:text-[#8E8E86] dark:hover:text-white"
                    >
                      {isOpen ? (
                        <ChevronUp className="h-3 w-3" />
                      ) : (
                        <ChevronDown className="h-3 w-3" />
                      )}
                      {isOpen
                        ? 'Hide details'
                        : `Evidence notes (${src.relevant_findings.length})`}
                    </button>
                    {isOpen && (
                      <div className="mt-2 space-y-2 rounded-lg border border-[#E3E3DD] bg-[#F6F6F3] p-3 text-[12px] dark:border-[#2A2A2A] dark:bg-[#1C1C1C]">
                        {src.relevant_findings.length > 0 && (
                          <ul className="list-disc space-y-1 pl-4 text-[#2F2F2B] marker:text-[#E5482B] dark:text-[#CECEC6]">
                            {src.relevant_findings.map((rf, i) => (
                              <li key={i}>{rf}</li>
                            ))}
                          </ul>
                        )}
                        {src.verification_notes && (
                          <p className="text-[#66665F] dark:text-[#9A9A92]">
                            <span className="font-semibold">Audit: </span>
                            {src.verification_notes}
                          </p>
                        )}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
