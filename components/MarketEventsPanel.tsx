"use client";

import { useEffect, useMemo, useState } from "react";
import { Link as LinkIcon, Newspaper, Plus, RefreshCw } from "lucide-react";
import { createMarketEvent, crawlNews, listMarketEvents, listNews } from "@/lib/api";
import { importanceLabel, valueLabel, verifiedStatusLabel } from "@/lib/fieldLabels";
import type { MarketEvent, NewsCrawlResponse, NewsEvent, Province } from "@/types";

type ImportanceLevel = "high" | "medium" | "low";

const eventTypes = [
  "market_rule_change",
  "price_limit_change",
  "renewable_policy",
  "tie_line_outage",
  "weather_extreme",
  "load_event",
  "generation_event",
  "trading_notice",
  "settlement_rule",
  "market_news",
  "other"
];

const eventTypeText: Record<string, string> = {
  market_rule_change: "市场规则变化",
  price_limit_change: "限价规则变化",
  renewable_policy: "新能源政策",
  tie_line_outage: "联络线检修",
  weather_extreme: "极端天气",
  load_event: "负荷异常",
  generation_event: "机组异常",
  trading_notice: "交易公告",
  settlement_rule: "结算规则",
  market_news: "市场新闻",
  other: "其他"
};

interface MarketEventsPanelProps {
  province: Province;
}

function today() {
  const current = new Date();
  const offset = current.getTimezoneOffset();
  return new Date(current.getTime() - offset * 60_000).toISOString().slice(0, 10);
}

function daysAgo(days: number) {
  const current = new Date();
  current.setDate(current.getDate() - days);
  const offset = current.getTimezoneOffset();
  return new Date(current.getTime() - offset * 60_000).toISOString().slice(0, 10);
}

function joinText(value: string[] | "all" | undefined) {
  if (!value) return "-";
  return Array.isArray(value) ? value.join("、") : value === "all" ? "全部" : value;
}

function verificationClass(status: string) {
  if (status === "verified") return "border-emerald-200 bg-emerald-50 text-emerald-700";
  if (status === "deprecated") return "border-slate-200 bg-slate-50 text-slate-600";
  return "border-amber-200 bg-amber-50 text-amber-700";
}

function NewsCard({ news }: { news: NewsEvent }) {
  return (
    <article className="rounded-lg border border-slate-200 bg-white p-4">
      <div className="flex flex-col gap-2 md:flex-row md:items-start md:justify-between">
        <div>
          <h4 className="text-sm font-semibold leading-6 text-slate-950">{news.title}</h4>
          <p className="mt-1 text-xs text-slate-500">
            {news.source_name || "-"} · {news.publish_date || news.event_date || "日期未知"}
          </p>
        </div>
        <span className={`shrink-0 rounded-full border px-2.5 py-1 text-xs ${verificationClass(news.verified_status)}`}>
          {verifiedStatusLabel(news.verified_status)}
        </span>
      </div>
      <p className="mt-3 line-clamp-3 text-xs leading-5 text-slate-600">
        {news.content_summary || "仅标题摘要，需进一步人工核验。"}
      </p>
      <div className="mt-3 flex flex-wrap gap-2 text-xs">
        <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-1 text-slate-600">
          {valueLabel("event_type", news.event_type)}
        </span>
        <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-1 text-slate-600">
          省份：{joinText(news.province)}
        </span>
        <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-1 text-slate-600">
          重要性：{importanceLabel(news.importance)}
        </span>
        {(news.related_factors || []).map((factor) => (
          <span key={factor} className="rounded-full border border-sky-200 bg-sky-50 px-2 py-1 text-sky-700">
            {factor}
          </span>
        ))}
      </div>
      {news.source_url && (
        <a
          className="mt-3 inline-flex items-center gap-1 text-xs text-sky-700 hover:text-sky-800"
          href={news.source_url}
          target="_blank"
          rel="noreferrer"
        >
          <LinkIcon size={13} />
          查看来源
        </a>
      )}
    </article>
  );
}

export function MarketEventsPanel({ province }: MarketEventsPanelProps) {
  const [events, setEvents] = useState<MarketEvent[]>([]);
  const [news, setNews] = useState<NewsEvent[]>([]);
  const [loading, setLoading] = useState(false);
  const [newsLoading, setNewsLoading] = useState(false);
  const [error, setError] = useState("");
  const [newsError, setNewsError] = useState("");
  const [crawlResult, setCrawlResult] = useState<NewsCrawlResponse | null>(null);
  const [newsForm, setNewsForm] = useState({
    start_date: daysAgo(30),
    end_date: today(),
    keywords: "电力现货,新能源",
    source_ids: "bjx_power"
  });
  const [form, setForm] = useState({
    event_date: today(),
    event_type: "market_rule_change",
    title: "",
    summary: "",
    importance: "medium" as ImportanceLevel,
    affected_factors: "renewable,bidding_space",
    tags: ""
  });

  const highImportanceEvents = useMemo(
    () => events.filter((event) => event.importance === "high").slice(0, 5),
    [events]
  );

  const loadEvents = async () => {
    setLoading(true);
    setError("");
    try {
      const response = await listMarketEvents({ province });
      setEvents(response.events);
    } catch (err) {
      setError(err instanceof Error ? err.message : "市场事件加载失败");
    } finally {
      setLoading(false);
    }
  };

  const loadNews = async () => {
    setNewsLoading(true);
    setNewsError("");
    try {
      const response = await listNews({
        province,
        start_date: newsForm.start_date,
        end_date: newsForm.end_date,
        keyword: newsForm.keywords.split(",").map((item) => item.trim()).filter(Boolean)[0],
        limit: 50
      });
      setNews(response.news ?? []);
    } catch (err) {
      setNewsError(err instanceof Error ? err.message : "新闻列表加载失败");
    } finally {
      setNewsLoading(false);
    }
  };

  useEffect(() => {
    loadEvents();
    loadNews();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [province]);

  const crawl = async () => {
    setNewsLoading(true);
    setNewsError("");
    setCrawlResult(null);
    try {
      const response = await crawlNews({
        province,
        start_date: newsForm.start_date,
        end_date: newsForm.end_date,
        keywords: newsForm.keywords.split(",").map((item) => item.trim()).filter(Boolean),
        source_ids: newsForm.source_ids.split(",").map((item) => item.trim()).filter(Boolean)
      });
      setCrawlResult(response);
      await loadNews();
    } catch (err) {
      setNewsError(err instanceof Error ? err.message : "新闻抓取失败");
    } finally {
      setNewsLoading(false);
    }
  };

  const submit = async () => {
    if (!form.title.trim()) {
      setError("请填写事件标题");
      return;
    }
    setLoading(true);
    setError("");
    try {
      await createMarketEvent({
        event_date: form.event_date,
        province: [province],
        event_type: form.event_type,
        title: form.title,
        summary: form.summary,
        source_name: "manual",
        source_url: null,
        source_type: "manual",
        importance: form.importance,
        affected_factors: form.affected_factors.split(",").map((item) => item.trim()).filter(Boolean),
        tags: form.tags.split(",").map((item) => item.trim()).filter(Boolean)
      });
      setForm((current) => ({ ...current, title: "", summary: "", tags: "" }));
      await loadEvents();
    } catch (err) {
      setError(err instanceof Error ? err.message : "市场事件保存失败");
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="console-card rounded-lg p-5">
      <div className="mb-4 flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <h2 className="text-xl font-semibold text-slate-950">市场事件与规则上下文</h2>
          <p className="mt-1 text-sm text-slate-500">
            市场事件用于解释风险形成背景，辅助复核边界条件和规则有效性。
          </p>
        </div>
        <button
          className="inline-flex items-center gap-2 rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-700 hover:bg-slate-50"
          onClick={loadEvents}
          disabled={loading}
        >
          <RefreshCw size={16} />
          {loading ? "加载中" : "刷新"}
        </button>
      </div>

      <div className="mb-4 rounded-lg border border-slate-200 bg-white p-4">
        <div className="mb-3 flex flex-col gap-2 md:flex-row md:items-center md:justify-between">
          <div>
            <h3 className="text-sm font-semibold text-slate-950">新闻事件采集</h3>
            <p className="mt-1 text-xs text-slate-500">
              新闻仅作为市场背景和复核线索，未核验新闻不得作为强证据。
            </p>
          </div>
          <button
            className="inline-flex items-center justify-center gap-2 rounded-md border border-sky-200 bg-sky-50 px-4 py-2 text-sm font-medium text-sky-700 hover:bg-sky-100 disabled:cursor-not-allowed disabled:opacity-60"
            onClick={crawl}
            disabled={newsLoading}
          >
            <Newspaper size={16} />
            {newsLoading ? "抓取中" : "抓取新闻"}
          </button>
        </div>
        <div className="grid gap-3 md:grid-cols-4">
          <label className="space-y-1 text-xs text-slate-500">
            <span>省份</span>
            <input
              className="w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900"
              value={province}
              readOnly
            />
          </label>
          <label className="space-y-1 text-xs text-slate-500">
            <span>开始日期</span>
            <input
              className="w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-sky-400"
              type="date"
              value={newsForm.start_date}
              onChange={(event) => setNewsForm({ ...newsForm, start_date: event.target.value })}
            />
          </label>
          <label className="space-y-1 text-xs text-slate-500">
            <span>结束日期</span>
            <input
              className="w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-sky-400"
              type="date"
              value={newsForm.end_date}
              onChange={(event) => setNewsForm({ ...newsForm, end_date: event.target.value })}
            />
          </label>
          <label className="space-y-1 text-xs text-slate-500">
            <span>新闻源</span>
            <select
              className="w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-sky-400"
              value={newsForm.source_ids}
              onChange={(event) => setNewsForm({ ...newsForm, source_ids: event.target.value })}
            >
              <option value="bjx_power">北极星电力网</option>
              <option value="manual_news">手工新闻源</option>
            </select>
          </label>
          <label className="space-y-1 text-xs text-slate-500 md:col-span-4">
            <span>关键词</span>
            <input
              className="w-full rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-sky-400"
              placeholder="电力现货,新能源"
              value={newsForm.keywords}
              onChange={(event) => setNewsForm({ ...newsForm, keywords: event.target.value })}
            />
          </label>
        </div>
        {crawlResult && (
          <div className={`mt-3 rounded-md border px-3 py-2 text-xs ${
            crawlResult.status === "partial"
              ? "border-amber-200 bg-amber-50 text-amber-700"
              : crawlResult.status === "failed"
                ? "border-rose-200 bg-rose-50 text-rose-700"
                : "border-emerald-200 bg-emerald-50 text-emerald-700"
          }`}>
            抓取状态：{crawlResult.status === "completed" ? "完成" : crawlResult.status === "partial" ? "部分完成" : "失败"}；
            获取 {crawlResult.total_fetched} 条，新增 {crawlResult.total_saved} 条。
            {crawlResult.sources.some((item) => item.status === "failed") && (
              <span> 部分新闻源失败：{crawlResult.sources.filter((item) => item.status === "failed").map((item) => `${item.source_name}(${item.error})`).join("；")}</span>
            )}
          </div>
        )}
        {newsError && <p className="mt-3 text-xs text-amber-700">{newsError}</p>}
      </div>

      <div className="mb-4 rounded-lg border border-slate-200 bg-white p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <h3 className="text-sm font-semibold text-slate-950">新闻事件列表</h3>
          <span className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs text-slate-600">
            {news.length} 条
          </span>
        </div>
        {news.length ? (
          <div className="grid gap-3 xl:grid-cols-2">
            {news.map((item) => (
              <NewsCard key={item.news_id} news={item} />
            ))}
          </div>
        ) : (
          <div className="rounded-md border border-slate-200 bg-slate-50 p-4 text-sm text-slate-500">
            暂无新闻事件。可点击“抓取新闻”，或先使用手工新闻源录入。
          </div>
        )}
      </div>

      <div className="mb-4 rounded-lg border border-sky-200 bg-sky-50 p-4">
        <h3 className="text-sm font-semibold text-sky-900">事件归因分析</h3>
        <p className="mt-2 text-sm leading-6 text-sky-800">
          当前模块用于沉淀规则变化、天气异常、联络线检修和交易公告等外部信息，后续会与历史预测偏差和收益回测一起用于解释规则失效原因。
        </p>
        <p className="mt-1 text-xs leading-5 text-sky-700">
          市场事件不会直接改变正负价差概率，必须经过历史校验后才能转化为规则调整依据。
        </p>
      </div>

      <div className="grid gap-4 xl:grid-cols-[420px_1fr]">
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <h3 className="mb-3 text-sm font-semibold text-slate-950">手工录入市场事件</h3>
          <div className="grid gap-3">
            <input
              className="rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-sky-400"
              type="date"
              value={form.event_date}
              onChange={(event) => setForm({ ...form, event_date: event.target.value })}
            />
            <select
              className="rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-sky-400"
              value={form.event_type}
              onChange={(event) => setForm({ ...form, event_type: event.target.value })}
            >
              {eventTypes.map((type) => (
                <option key={type} value={type}>{eventTypeText[type] || type}</option>
              ))}
            </select>
            <input
              className="rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-sky-400"
              placeholder="事件标题"
              value={form.title}
              onChange={(event) => setForm({ ...form, title: event.target.value })}
            />
            <textarea
              className="min-h-24 rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-sky-400"
              placeholder="事件摘要"
              value={form.summary}
              onChange={(event) => setForm({ ...form, summary: event.target.value })}
            />
            <select
              className="rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-sky-400"
              value={form.importance}
              onChange={(event) => setForm({ ...form, importance: event.target.value as ImportanceLevel })}
            >
              <option value="high">高</option>
              <option value="medium">中</option>
              <option value="low">低</option>
            </select>
            <input
              className="rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-sky-400"
              placeholder="影响因子，用英文逗号分隔"
              value={form.affected_factors}
              onChange={(event) => setForm({ ...form, affected_factors: event.target.value })}
            />
            <input
              className="rounded-md border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 outline-none focus:border-sky-400"
              placeholder="标签，用英文逗号分隔"
              value={form.tags}
              onChange={(event) => setForm({ ...form, tags: event.target.value })}
            />
            <button
              className="inline-flex items-center justify-center gap-2 rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-60"
              onClick={submit}
              disabled={loading}
            >
              <Plus size={16} />
              保存事件
            </button>
          </div>
          {error && <p className="mt-3 text-xs text-amber-700">{error}</p>}
        </div>

        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <h3 className="text-sm font-semibold text-slate-950">近期事件列表</h3>
            <span className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs text-slate-600">
              {events.length} 条
            </span>
          </div>
          {highImportanceEvents.length > 0 && (
            <div className="mb-4 rounded-md border border-amber-200 bg-amber-50 p-3 text-xs leading-5 text-amber-800">
              高重要性事件：{highImportanceEvents.map((event) => event.title).join("；")}
            </div>
          )}
          <div className="table-scrollbar overflow-auto">
            <table className="min-w-[860px] w-full text-sm">
              <thead className="bg-slate-50 text-left text-xs text-slate-500">
                <tr>
                  <th className="border-b border-line px-3 py-3">事件日期</th>
                  <th className="border-b border-line px-3 py-3">省份</th>
                  <th className="border-b border-line px-3 py-3">事件类型</th>
                  <th className="border-b border-line px-3 py-3">标题</th>
                  <th className="border-b border-line px-3 py-3">重要性</th>
                  <th className="border-b border-line px-3 py-3">影响因子</th>
                </tr>
              </thead>
              <tbody>
                {events.map((event) => (
                  <tr key={event.event_id} className="hover:bg-slate-50">
                    <td className="border-b border-line px-3 py-3 text-slate-700">{event.event_date}</td>
                    <td className="border-b border-line px-3 py-3">{Array.isArray(event.province) ? event.province.join("、") : event.province}</td>
                    <td className="border-b border-line px-3 py-3">{eventTypeText[event.event_type] || event.event_type}</td>
                    <td className="border-b border-line px-3 py-3 text-slate-950">{event.title}</td>
                    <td className="border-b border-line px-3 py-3">{importanceLabel(event.importance)}</td>
                    <td className="border-b border-line px-3 py-3">{event.affected_factors.join("、") || "-"}</td>
                  </tr>
                ))}
                {!events.length && (
                  <tr>
                    <td className="px-3 py-6 text-sm text-slate-500" colSpan={6}>
                      暂无市场事件。可先手工录入规则变化、天气异常、联络线检修或交易公告。
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </section>
  );
}
