"use client";

import type { FengXiaoxianEvidence } from "@/types";

export function FengXiaoxianEvidencePanel({ evidence }: { evidence?: FengXiaoxianEvidence[] }) {
  if (!evidence?.length) {
    return null;
  }
  return (
    <div className="mt-3 space-y-2">
      <div className="text-xs font-semibold text-slate-500">参考依据</div>
      {evidence.map((item, index) => (
        <div key={`${item.title}-${index}`} className="rounded-md border border-slate-200 bg-slate-50 p-3">
          <div className="text-sm font-semibold text-slate-900">{item.title}</div>
          {item.summary ? <p className="mt-1 text-xs leading-5 text-slate-600">{item.summary}</p> : null}
          {item.source || item.url ? (
            <div className="mt-2 text-[11px] text-slate-500">
              {item.source ? <span>{item.source}</span> : null}
              {item.url ? (
                <a className="ml-2 text-sky-600 hover:text-sky-500" href={item.url} target="_blank" rel="noreferrer">
                  查看来源
                </a>
              ) : null}
            </div>
          ) : null}
        </div>
      ))}
    </div>
  );
}
