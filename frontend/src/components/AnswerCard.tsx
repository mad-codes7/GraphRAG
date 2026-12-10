import type { Claim } from '../types';

interface AnswerCardProps {
  answer: string;
  claims: Claim[];
  darkMode?: boolean;
  onCitationClick?: (eid: string) => void;
}

/** Collect unique citation IDs across all validated claims while preserving order. */
function collectCitationIds(claims: Claim[]): string[] {
  return Array.from(new Set((claims || []).flatMap(claim => claim.evidence_ids || [])));
}

export default function AnswerCard({ answer, claims, darkMode = false, onCitationClick }: AnswerCardProps) {
  const citationIds = collectCitationIds(claims);
  const answerTextClass = darkMode ? 'text-neutral-100' : 'text-slate-800';
  const badgeThemeClass = darkMode
    ? 'bg-white/10 text-neutral-200 border-white/10 hover:bg-white/20'
    : 'bg-slate-100 text-slate-700 border-slate-200 hover:bg-slate-200';

  return (
    <div className="space-y-2.5">
      <div className={`text-[15px] leading-7 whitespace-pre-wrap ${answerTextClass}`}>
        {answer}
      </div>

      {citationIds.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 pt-1">
          <span className={`text-xs ${darkMode ? 'text-neutral-400' : 'text-slate-500'}`}>
            Citations:
          </span>
          {citationIds.map(evidenceId => (
            <button
              key={evidenceId}
              type="button"
              onClick={() => onCitationClick?.(evidenceId)}
              title={evidenceId.startsWith('S') ? 'Open document at cited page' : 'View path in Evidence panel'}
              className={`px-2 py-0.5 text-[11px] font-semibold rounded-md border transition-colors ${badgeThemeClass}`}
            >
              {evidenceId}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
