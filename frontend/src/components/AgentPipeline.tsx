import { motion } from 'framer-motion';
import { Check } from 'lucide-react';

const STAGES = [
  { id: 'planner', num: '01', label: 'Plan', detail: 'Scope & questions' },
  { id: 'supervisor', num: '02', label: 'Supervise', detail: 'Delegate & gate' },
  { id: 'researcher', num: '03', label: 'Research', detail: 'Search & summarize' },
  { id: 'verifier', num: '04', label: 'Verify', detail: 'Cross-source audit' },
  { id: 'report_writer', num: '05', label: 'Synthesize', detail: 'Draft & cite' },
];

const STAGE_ORDER: Record<string, number> = {
  system: -1,
  planner: 0,
  supervisor: 1,
  researcher: 2,
  verifier: 3,
  report_writer: 4,
};

interface AgentPipelineProps {
  currentAgent?: string | null;
  status: string;
}

export function AgentPipeline({ currentAgent, status }: AgentPipelineProps) {
  const activeIdx =
    status === 'completed'
      ? 5
      : currentAgent && currentAgent in STAGE_ORDER
      ? STAGE_ORDER[currentAgent]
      : -1;

  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:gap-0">
      {STAGES.map((stage, idx) => {
        const isActive = status === 'running' && activeIdx === idx;
        const isDone = status === 'completed' || (activeIdx > idx && status !== 'queued');
        const isLast = idx === STAGES.length - 1;

        return (
          <div key={stage.id} className="flex flex-1 items-center">
            <div className="flex items-center gap-2.5 min-w-0">
              <div className="relative shrink-0">
                <motion.div
                  initial={false}
                  animate={{ scale: isActive ? 1.06 : 1 }}
                  className={`flex h-7 w-7 items-center justify-center rounded-full border font-mono text-[10.5px] font-semibold transition-colors ${
                    isDone
                      ? 'border-[#121210] bg-[#121210] text-white dark:border-[#F2F2EE] dark:bg-[#F2F2EE] dark:text-[#0D0D0D]'
                      : isActive
                      ? 'border-[#E5482B] bg-[#E5482B] text-white dark:border-[#F25C3E] dark:bg-[#F25C3E]'
                      : 'border-[#DCDCD4] bg-transparent text-[#8E8E86] dark:border-[#303030] dark:text-[#6C6C66]'
                  }`}
                >
                  {isDone ? <Check className="h-3.5 w-3.5 stroke-[2.5]" /> : stage.num}
                </motion.div>
                {isActive && (
                  <span className="pointer-events-none absolute -inset-1 rounded-full border border-[#E5482B]/40 animate-ping" />
                )}
              </div>
              <div className="min-w-0">
                <p
                  className={`text-[12.5px] font-semibold leading-tight truncate ${
                    isActive
                      ? 'text-[#E5482B] dark:text-[#FF856B]'
                      : isDone
                      ? 'text-[#121210] dark:text-[#F2F2EE]'
                      : 'text-[#8E8E86] dark:text-[#6E6E68]'
                  }`}
                >
                  {stage.label}
                </p>
                <p className="text-[11px] text-[#8E8E86] dark:text-[#6E6E68] truncate hidden md:block">
                  {stage.detail}
                </p>
              </div>
            </div>
            {!isLast && (
              <div className="mx-3 hidden h-px flex-1 bg-[#E3E3DD] sm:block dark:bg-[#2A2A2A]">
                <motion.div
                  initial={false}
                  animate={{ width: isDone ? '100%' : '0%' }}
                  transition={{ duration: 0.35 }}
                  className="h-full bg-[#121210] dark:bg-[#F2F2EE]"
                />
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
