"use client";

import type { FengXiaoxianChartResult, FengXiaoxianTableResult } from "@/types";

export function FengXiaoxianChartResult({
  chart,
  table
}: {
  chart?: FengXiaoxianChartResult | null;
  table?: FengXiaoxianTableResult | null;
}) {
  if (!chart && !table) {
    return null;
  }
  const rows = table?.rows ?? chart?.points ?? chart?.rows ?? [];
  const columns = table?.columns ?? (rows[0] ? Object.keys(rows[0]) : []);
  return (
    <div className="mt-3 rounded-md border border-slate-200 bg-white p-3">
      {chart ? (
        <div className="mb-2">
          <div className="text-xs font-semibold text-slate-800">{chart.title}</div>
          <div className="mt-2 h-16 rounded border border-slate-100 bg-[linear-gradient(90deg,rgba(148,163,184,.18)_1px,transparent_1px),linear-gradient(0deg,rgba(148,163,184,.18)_1px,transparent_1px)] bg-[size:18px_18px]">
            <div className="flex h-full items-center justify-center text-xs text-slate-500">
              {chart.type === "scatter" ? "相关性样本点预览" : "分析结果预览"}
            </div>
          </div>
        </div>
      ) : null}
      {columns.length ? (
        <div className="max-h-44 overflow-auto">
          <table className="w-full text-left text-[11px] text-slate-600">
            <thead className="sticky top-0 bg-slate-50 text-slate-500">
              <tr>
                {columns.slice(0, 5).map((column) => (
                  <th key={column} className="px-2 py-1 font-semibold">
                    {column}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.slice(0, 12).map((row, index) => (
                <tr key={index} className="border-t border-slate-100">
                  {columns.slice(0, 5).map((column) => (
                    <td key={column} className="px-2 py-1">
                      {String((row as Record<string, unknown>)[column] ?? "")}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  );
}
