import React from 'react';
import { Bot, CheckCircle2 } from 'lucide-react';
import type { Claim } from '../types';

interface AnswerCardProps {
  answer: string;
  claims: Claim[];
}

export default function AnswerCard({ answer, claims }: AnswerCardProps) {
  return (
    <div className="space-y-6">
      <div className="flex items-center space-x-3 text-blue-600 border-b border-slate-100 pb-4">
        <Bot size={28} />
        <h2 className="text-xl font-bold text-slate-800">Generated Answer</h2>
      </div>
      
      <div className="prose prose-slate max-w-none text-slate-700 leading-relaxed text-lg">
        {answer}
      </div>
      
      {claims && claims.length > 0 && (
        <div className="mt-8 pt-6 border-t border-slate-100">
          <h3 className="text-sm font-semibold uppercase tracking-wider text-slate-500 mb-4">Supported Claims</h3>
          <ul className="space-y-3">
            {claims.map((claim, idx) => (
              <li key={idx} className="flex items-start space-x-3 bg-slate-50 p-3 rounded-lg">
                <CheckCircle2 className="text-green-500 mt-0.5 flex-shrink-0" size={18} />
                <span className="text-slate-700 font-medium">{claim.text}</span>
                <span className="flex gap-1 ml-auto">
                  {claim.evidence_ids.map(eid => (
                    <span key={eid} className="px-2 py-0.5 bg-blue-100 text-blue-700 text-xs font-bold rounded">
                      {eid}
                    </span>
                  ))}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
