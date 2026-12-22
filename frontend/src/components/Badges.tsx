import type { SessionStatus, VerificationStatus } from '../types/research';

export function StatusBadge({ status }: { status: SessionStatus | string }) {
  const cfg: Record<string, { label: string; dot: string; text: string; pulse?: boolean }> = {
    completed: {
      label: 'Completed',
      dot: 'bg-emerald-600 dark:bg-emerald-400',
      text: 'text-[#2D2D28] dark:text-[#D5D5CD]',
    },
    running: {
      label: 'Running',
      dot: 'bg-[#E5482B] dark:bg-[#F25C3E]',
      text: 'text-[#C8371C] dark:text-[#FF856B]',
      pulse: true,
    },
    queued: {
      label: 'Queued',
      dot: 'bg-amber-500',
      text: 'text-[#66665F] dark:text-[#A4A49C]',
    },
    failed: {
      label: 'Failed',
      dot: 'bg-rose-600 dark:bg-rose-400',
      text: 'text-rose-700 dark:text-rose-300',
    },
    cancelled: {
      label: 'Cancelled',
      dot: 'bg-[#9A9A92]',
      text: 'text-[#66665F] dark:text-[#8E8E86]',
    },
  };
  const item = cfg[status] ?? cfg.queued;

  return (
    <span className={`inline-flex items-center gap-1.5 text-[11.5px] font-medium ${item.text}`}>
      <span className="relative flex h-1.5 w-1.5">
        {item.pulse && (
          <span
            className={`absolute inline-flex h-full w-full animate-ping rounded-full opacity-75 ${item.dot}`}
          />
        )}
        <span className={`relative inline-flex h-1.5 w-1.5 rounded-full ${item.dot}`} />
      </span>
      {item.label}
    </span>
  );
}

export function VerificationBadge({ status }: { status: VerificationStatus | string }) {
  const map: Record<string, { label: string; cls: string }> = {
    verified: {
      label: 'Verified',
      cls: 'border-emerald-600/20 bg-emerald-600/[0.08] text-emerald-800 dark:border-emerald-400/25 dark:bg-emerald-400/10 dark:text-emerald-300',
    },
    partially_verified: {
      label: 'Partial',
      cls: 'border-[#E3E3DD] bg-[#F6F6F3] text-[#3D3D38] dark:border-[#303030] dark:bg-[#202020] dark:text-[#D0D0C8]',
    },
    contradicted: {
      label: 'Disputed',
      cls: 'border-rose-600/25 bg-rose-600/[0.08] text-rose-700 dark:border-rose-400/25 dark:bg-rose-400/10 dark:text-rose-300',
    },
    unverified: {
      label: 'Unverified',
      cls: 'border-amber-600/25 bg-amber-500/10 text-amber-800 dark:border-amber-400/25 dark:bg-amber-400/10 dark:text-amber-300',
    },
    pending: {
      label: 'Pending',
      cls: 'border-[#E3E3DD] bg-transparent text-[#7A7A72] dark:border-[#2C2C2C] dark:text-[#8E8E86]',
    },
  };
  const cfg = map[status] ?? map.pending;
  return (
    <span
      className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[10.5px] font-medium ${cfg.cls}`}
    >
      {cfg.label}
    </span>
  );
}

export function DepthBadge({ depth }: { depth: string }) {
  return (
    <span className="inline-flex items-center rounded border border-[#E3E3DD] bg-[#F6F6F3] px-1.5 py-0.5 font-mono text-[10px] font-medium uppercase tracking-wide text-[#5C5C55] dark:border-[#2D2D2D] dark:bg-[#1E1E1E] dark:text-[#A0A098]">
      {depth}
    </span>
  );
}
