import type { Claim } from '../types';

interface AnswerCardProps {
  answer: string;
  claims: Claim[];
  darkMode?: boolean;
  onCitationClick?: (eid: string) => void;
}

export default function AnswerCard({ answer, claims, darkMode = false, onCitationClick }: AnswerCardProps) {
  const uniqueCitations = Array.from(
    new Set((claims || []).flatMap(c => c.evidence_ids || []))
  );

  return (
    <div className="space-y-2.5">
      <div
        className={`text-[15px] leading-7 whitespace-pre-wrap ${
          darkMode ? 'text-neutral-100' : 'text-slate-800'
        }`}
      >
        {answer}
      </div>

      {uniqueCitations.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 pt-1">
          <span className={`text-xs ${darkMode ? 'text-neutral-400' : 'text-slate-500'}`}>
            Citations:
          </span>
          {uniqueCitations.map(eid => (
            <button
              key={eid}
              type="button"
              onClick={() => onCitationClick?.(eid)}
              title={eid.startsWith('S') ? 'Open document at cited page' : 'View path in Evidence panel'}
              className={`px-2 py-0.5 text-[11px] font-semibold rounded-md border transition-colors ${
                darkMode
                  ? 'bg-white/10 text-neutral-200 border-white/10 hover:bg-white/20'
                  : 'bg-slate-100 text-slate-700 border-slate-200 hover:bg-slate-200'
              }`}
            >
              {eid}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
