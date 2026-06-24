"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BarChart3,
  Bot,
  ChartNoAxesCombined,
  ClipboardList,
  Gauge
} from "lucide-react";

const navItems = [
  { href: "/dashboard", label: "总览", icon: Gauge },
  { href: "/harness", label: "自动探索", icon: Bot },
  { href: "/backtest", label: "收益回测", icon: ChartNoAxesCombined },
  { href: "/market-events", label: "市场事件", icon: ClipboardList }
];

export function AppNavigation({ variant = "top" }: { variant?: "top" | "side" }) {
  const pathname = usePathname();

  if (variant === "side") {
    return (
      <nav className="console-card sticky top-4 rounded-lg p-3">
        <div className="mb-3 px-2 text-xs font-semibold tracking-wide text-slate-500">
          页面导航
        </div>
        <div className="flex flex-col gap-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href || (pathname === "/" && item.href === "/dashboard");
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`inline-flex items-center gap-2 rounded-md border px-3 py-2 text-sm font-medium transition ${
                  active
                    ? "border-sky-200 bg-sky-50 text-sky-700"
                    : "border-transparent text-slate-600 hover:border-line hover:bg-slate-50 hover:text-slate-950"
                }`}
              >
                <Icon size={16} />
                {item.label}
              </Link>
            );
          })}
        </div>
      </nav>
    );
  }

  return (
    <nav className="console-card rounded-lg p-2">
      <div className="flex gap-2 overflow-x-auto">
        {navItems.map((item) => {
          const Icon = item.icon;
          const active = pathname === item.href || (pathname === "/" && item.href === "/dashboard");
          return (
            <Link
              key={item.href}
              href={item.href}
              className={`inline-flex shrink-0 items-center gap-2 rounded-md border px-3 py-2 text-sm font-medium transition ${
                active
                  ? "border-sky-200 bg-sky-50 text-sky-700"
                  : "border-transparent text-slate-600 hover:border-line hover:bg-slate-50 hover:text-slate-950"
              }`}
            >
              <Icon size={16} />
              {item.label}
            </Link>
          );
        })}
        <div className="ml-auto hidden shrink-0 items-center gap-2 px-3 py-2 text-xs text-slate-500 xl:inline-flex">
          <BarChart3 size={15} />
          价差风险评估 · 规则探索 · 收益校验
        </div>
      </div>
    </nav>
  );
}
