import { useMemo, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Copy, Check, Download, ExternalLink, FileDown, X } from 'lucide-react';
import { AnimatePresence, motion } from 'framer-motion';
import type { ReportData, SourceItem } from '../types/research';
import { api } from '../services/api';
import { VerificationBadge } from './Badges';

interface ReportViewerProps {
  report: ReportData;
  sources: SourceItem[];
  researchId: string;
}

function linkifyCitations(md: string): string {
  return md.replace(/\[((?:S\d+)(?:\s*,\s*S\d+)*)\]/g, (_match, group: string) => {
    return group
      .split(',')
      .map((s) => s.trim())
      .map((code) => `[${code}](#cite-${code})`)
      .join(' ');
  });
}

export function ReportViewer({ report, sources, researchId }: ReportViewerProps) {
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [activeSource, setActiveSource] = useState<SourceItem | null>(null);

  const sourceMap = useMemo(() => {
    const map = new Map<string, SourceItem>();
    for (const s of sources) map.set(s.source_code, s);
    return map;
  }, [sources]);

  const copyText = async (id: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      setTimeout(() => setCopiedId(null), 1600);
    } catch {
      // clipboard blocked
    }
  };

  return (
    <div className="grid grid-cols-1 gap-8 xl:grid-cols-[210px_1fr]">
      {/* Minimal Sticky Outline */}
      <aside className="hidden xl:block">
        <div className="sticky top-8 space-y-5">
          <div>
            <p className="mb-2.5 px-2 text-[11px] font-semibold uppercase tracking-[0.08em] text-[#8E8E86]">
              On this page
            </p>
            <nav className="space-y-0.5 border-l border-[#E3E3DD] dark:border-[#262626]">
              {report.sections.map((sec) => (
                <a
                  key={sec.id}
                  href={`#section-${sec.id}`}
                  className="-ml-px block truncate border-l border-transparent py-1.5 pl-3 text-[12.5px] text-[#66665F] hover:border-[#E5482B] hover:text-[#121210] dark:text-[#8E8E86] dark:hover:border-[#F25C3E] dark:hover:text-[#F2F2EE] transition-colors"
                >
                  {sec.heading}
                </a>
              ))}
              {report.references.length > 0 && (
                <a
                  href="#section-references"
                  className="-ml-px block truncate border-l border-transparent py-1.5 pl-3 text-[12.5px] text-[#66665F] hover:border-[#E5482B] hover:text-[#121210] dark:text-[#8E8E86] dark:hover:border-[#F25C3E] dark:hover:text-[#F2F2EE] transition-colors"
                >
                  References ({report.references.length})
                </a>
              )}
            </nav>
          </div>

          <div className="space-y-2 border-t border-[#E3E3DD] pt-4 dark:border-[#262626]">
            <a href={api.downloadUrl(researchId, 'pdf')} className="btn-primary w-full !py-2">
              <Download className="h-3.5 w-3.5" />
              Export PDF
            </a>
            <a href={api.downloadUrl(researchId, 'markdown')} className="btn-ghost w-full !py-2">
              <FileDown className="h-3.5 w-3.5" />
              Export Markdown
            </a>
          </div>
        </div>
      </aside>

      {/* Clean Editorial Reading Surface */}
      <article className="panel overflow-hidden">
        <header className="border-b border-[#EFEFEB] px-6 py-8 sm:px-10 dark:border-[#242424]">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="max-w-2xl">
              <div className="flex flex-wrap items-center gap-2 font-mono text-[11px] text-[#7A7A72]">
                <span>{new Date(report.created_at).toLocaleDateString()}</span>
                <span>·</span>
                <span className="tabular">{report.word_count.toLocaleString()} words</span>
                <span>·</span>
                <span className="tabular">{report.references.length} sources</span>
              </div>
              <h1 className="mt-2.5 font-display text-[28px] font-semibold leading-[1.15] tracking-[-0.03em] text-[#121210] sm:text-[34px] dark:text-white">
                {report.title}
              </h1>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button onClick={() => copyText('full', report.markdown_content)} className="btn-ghost">
                {copiedId === 'full' ? (
                  <Check className="h-3.5 w-3.5 text-emerald-600" />
                ) : (
                  <Copy className="h-3.5 w-3.5" />
                )}
                {copiedId === 'full' ? 'Copied' : 'Copy'}
              </button>
              <a href={api.downloadUrl(researchId, 'markdown')} className="btn-ghost xl:hidden">
                <FileDown className="h-3.5 w-3.5" />
                MD
              </a>
              <a href={api.downloadUrl(researchId, 'pdf')} className="btn-primary xl:hidden">
                <Download className="h-3.5 w-3.5" />
                PDF
              </a>
            </div>
          </div>
        </header>

        <div className="px-6 py-2 sm:px-10">
          {report.sections.map((section, idx) => (
            <section
              key={section.id}
              id={`section-${section.id}`}
              className="group scroll-mt-8 border-b border-[#EFEFEB] py-8 last:border-b-0 dark:border-[#242424]"
            >
              <div className="mx-auto max-w-[72ch]">
                <div className="flex items-center justify-between gap-3">
                  <h2 className="font-display text-[21px] font-semibold tracking-[-0.025em] text-[#121210] dark:text-[#F5F5F0]">
                    <span className="mr-2.5 font-mono text-[12px] font-medium text-[#9A9A92]">
                      {String(idx + 1).padStart(2, '0')}
                    </span>
                    {section.heading}
                  </h2>
                  <button
                    onClick={() =>
                      copyText(section.id, `## ${section.heading}\n\n${section.markdown}`)
                    }
                    className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] text-[#8E8E86] opacity-100 hover:bg-[#EFEFEB] hover:text-[#121210] sm:opacity-0 sm:group-hover:opacity-100 dark:hover:bg-[#222222] dark:hover:text-white transition-all"
                  >
                    {copiedId === section.id ? (
                      <Check className="h-3 w-3 text-emerald-600" />
                    ) : (
                      <Copy className="h-3 w-3" />
                    )}
                    {copiedId === section.id ? 'Copied' : 'Copy'}
                  </button>
                </div>

                <div className="report-prose mt-3">
                  <ReactMarkdown
                    remarkPlugins={[remarkGfm]}
                    components={{
                      a({ href, children }) {
                        if (href?.startsWith('#cite-')) {
                          const code = href.replace('#cite-', '');
                          const src = sourceMap.get(code);
                          return (
                            <button
                              type="button"
                              onClick={() => src && setActiveSource(src)}
                              className="citation-pill"
                              title={src ? `${src.title} (${src.domain})` : code}
                            >
                              {children}
                            </button>
                          );
                        }
                        return (
                          <a href={href} target="_blank" rel="noopener noreferrer">
                            {children}
                          </a>
                        );
                      },
                    }}
                  >
                    {linkifyCitations(section.markdown)}
                  </ReactMarkdown>
                </div>
              </div>
            </section>
          ))}

          {report.references.length > 0 && (
            <section
              id="section-references"
              className="scroll-mt-8 border-t border-[#EFEFEB] py-8 dark:border-[#242424]"
            >
              <div className="mx-auto max-w-[72ch]">
                <h2 className="font-display text-[21px] font-semibold tracking-[-0.025em] text-[#121210] dark:text-[#F5F5F0]">
                  References
                </h2>
                <div className="mt-4 divide-y divide-[#EFEFEB] rounded-xl border border-[#E3E3DD] dark:divide-[#242424] dark:border-[#282828]">
                  {report.references.map((ref) => {
                    const full = sourceMap.get(ref.source_code);
                    return (
                      <div
                        key={ref.source_code}
                        className="flex flex-col justify-between gap-2 px-4 py-3 sm:flex-row sm:items-center hover:bg-[#F6F6F3]/60 dark:hover:bg-[#1A1A1A]/60 transition-colors"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-[11px] font-semibold text-[#E5482B] dark:text-[#FF856B]">
                              [{ref.source_code}]
                            </span>
                            <a
                              href={ref.url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="truncate text-[13.5px] font-medium text-[#121210] hover:underline dark:text-[#F2F2EE]"
                            >
                              {ref.title}
                            </a>
                          </div>
                          <p className="mt-0.5 pl-9 text-[11.5px] text-[#7A7A72]">
                            {ref.domain} · {ref.source_tier} · {ref.published_date || 'Undated'}
                          </p>
                        </div>
                        <div className="flex items-center gap-2 pl-9 sm:pl-0 shrink-0">
                          <VerificationBadge status={ref.verification_status} />
                          {full && (
                            <button
                              onClick={() => setActiveSource(full)}
                              className="text-[11.5px] font-medium text-[#66665F] hover:text-[#121210] dark:text-[#8E8E86] dark:hover:text-white"
                            >
                              Inspect
                            </button>
                          )}
                          <a
                            href={ref.url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="rounded p-1 text-[#8E8E86] hover:text-[#121210] dark:hover:text-white"
                            title="Open source"
                          >
                            <ExternalLink className="h-3.5 w-3.5" />
                          </a>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </section>
          )}
        </div>
      </article>

      {/* Citation Inspector Drawer */}
      <AnimatePresence>
        {activeSource && (
          <>
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={() => setActiveSource(null)}
              className="fixed inset-0 z-40 bg-black/40 backdrop-blur-[2px]"
            />
            <motion.div
              initial={{ x: '100%' }}
              animate={{ x: 0 }}
              exit={{ x: '100%' }}
              transition={{ type: 'spring', damping: 32, stiffness: 320 }}
              className="fixed inset-y-0 right-0 z-50 w-full max-w-md overflow-y-auto border-l border-[#E3E3DD] bg-white p-6 shadow-2xl dark:border-[#262626] dark:bg-[#141414]"
            >
              <div className="flex items-start justify-between gap-3">
                <div>
                  <span className="font-mono text-[11px] font-semibold text-[#E5482B] dark:text-[#FF856B]">
                    [{activeSource.source_code}] · {activeSource.domain}
                  </span>
                  <h3 className="mt-1 font-display text-[19px] font-semibold leading-snug tracking-[-0.02em] text-[#121210] dark:text-white">
                    {activeSource.title}
                  </h3>
                </div>
                <button
                  onClick={() => setActiveSource(null)}
                  className="rounded-lg p-1.5 text-[#7A7A72] hover:bg-[#EFEFEB] dark:hover:bg-[#222222]"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>

              <div className="mt-4 flex flex-wrap items-center gap-2">
                <VerificationBadge status={activeSource.verification_status} />
                <span className="rounded border border-[#E3E3DD] px-1.5 py-0.5 text-[10.5px] font-medium capitalize text-[#5C5C55] dark:border-[#2D2D2D] dark:text-[#A0A098]">
                  {activeSource.source_tier}
                </span>
                <span className="font-mono text-[11px] text-[#7A7A72]">
                  {activeSource.published_date || 'Undated'}
                </span>
              </div>

              <div className="mt-6 space-y-5 text-[13.5px]">
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#8E8E86]">
                    Extracted Summary
                  </p>
                  <p className="mt-1.5 leading-relaxed text-[#2F2F2B] dark:text-[#CECEC6]">
                    {activeSource.summary || activeSource.snippet || 'No summary extracted.'}
                  </p>
                </div>
                {activeSource.relevant_findings.length > 0 && (
                  <div>
                    <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#8E8E86]">
                      Key Facts & Figures
                    </p>
                    <ul className="mt-2 list-disc space-y-1.5 pl-4 text-[#2F2F2B] marker:text-[#E5482B] dark:text-[#CECEC6]">
                      {activeSource.relevant_findings.map((f, i) => (
                        <li key={i}>{f}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {activeSource.verification_notes && (
                  <div className="rounded-lg border border-[#E3E3DD] bg-[#F6F6F3] p-3 text-[12px] text-[#5C5C55] dark:border-[#282828] dark:bg-[#1C1C1C] dark:text-[#A4A49C]">
                    <span className="font-semibold text-[#121210] dark:text-white">Audit: </span>
                    {activeSource.verification_notes}
                  </div>
                )}
                <a
                  href={activeSource.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="btn-primary w-full !py-2.5"
                >
                  Open original source
                  <ExternalLink className="h-3.5 w-3.5" />
                </a>
              </div>
            </motion.div>
          </>
        )}
      </AnimatePresence>
    </div>
  );
}
