import { AnimatePresence, motion } from 'framer-motion';
import { X, Check, AlertCircle } from 'lucide-react';
import type { DashboardStats } from '../types/research';

interface SettingsModalProps {
  open: boolean;
  stats: DashboardStats | null;
  onClose: () => void;
}

export function SettingsModal({ open, stats, onClose }: SettingsModalProps) {
  return (
    <AnimatePresence>
      {open && (
        <>
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
            className="fixed inset-0 z-40 bg-black/45 backdrop-blur-[2px]"
          />
          <motion.div
            initial={{ opacity: 0, scale: 0.97, y: 6 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.97, y: 6 }}
            transition={{ duration: 0.16 }}
            className="pointer-events-none fixed inset-0 z-50 flex items-center justify-center p-4"
          >
            <div className="pointer-events-auto w-full max-w-md rounded-2xl border border-[#DFDFD8] bg-white p-6 shadow-2xl dark:border-[#2A2A2A] dark:bg-[#151515]">
              <div className="flex items-start justify-between">
                <div>
                  <h2 className="font-display text-[19px] font-semibold tracking-[-0.02em] text-[#121210] dark:text-white">
                    Runtime Environment
                  </h2>
                  <p className="mt-0.5 text-[12.5px] text-[#7A7A72]">
                    Active backend configuration & safety caps
                  </p>
                </div>
                <button
                  onClick={onClose}
                  className="rounded-lg p-1.5 text-[#7A7A72] hover:bg-[#EFEFEB] dark:hover:bg-[#222222]"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>

              {stats ? (
                <div className="mt-5 divide-y divide-[#EFEFEB] rounded-xl border border-[#E3E3DD] dark:divide-[#242424] dark:border-[#282828]">
                  <ConfigRow
                    label="Groq Model"
                    ok={stats.llm_configured}
                    value={stats.llm_configured ? stats.configured_model : 'Not configured'}
                  />
                  <ConfigRow
                    label="Search Provider"
                    ok={stats.search_configured}
                    value={
                      stats.search_configured
                        ? stats.search_provider
                        : `Missing ${stats.search_provider} key`
                    }
                  />
                  <ConfigRow
                    label="Database"
                    ok
                    value={stats.database_backend === 'postgresql' ? 'PostgreSQL' : 'SQLite local'}
                  />
                  <ConfigRow
                    label="Token Budget"
                    ok
                    value={`${stats.max_context_tokens.toLocaleString()} ctx / ${stats.max_output_tokens.toLocaleString()} out`}
                  />
                </div>
              ) : (
                <p className="mt-5 text-[13px] text-[#7A7A72]">Loading status...</p>
              )}

              <p className="mt-4 text-[12px] leading-relaxed text-[#7A7A72]">
                Edit <code className="font-mono text-[#121210] dark:text-[#D5D5CD]">.env</code> and
                restart the backend to change models, token limits, or search providers.
              </p>
            </div>
          </motion.div>
        </>
      )}
    </AnimatePresence>
  );
}

function ConfigRow({ label, value, ok }: { label: string; value: string; ok: boolean }) {
  return (
    <div className="flex items-center justify-between gap-3 px-3.5 py-2.5">
      <span className="text-[12.5px] text-[#66665F] dark:text-[#9A9A92]">{label}</span>
      <span className="flex items-center gap-1.5 font-mono text-[11.5px] text-[#121210] dark:text-[#F2F2EE]">
        <span className="truncate max-w-[200px]">{value}</span>
        {ok ? (
          <Check className="h-3.5 w-3.5 shrink-0 text-emerald-600 dark:text-emerald-400" />
        ) : (
          <AlertCircle className="h-3.5 w-3.5 shrink-0 text-amber-500" />
        )}
      </span>
    </div>
  );
}
