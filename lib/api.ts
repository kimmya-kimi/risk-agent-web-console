import type {
  AgentLogsResponse,
  AttributionHypothesesResponse,
  AttributionRunResponse,
  BacktestSummary,
  EvidenceContextResponse,
  FengXiaoxianChatRequest,
  FengXiaoxianChatResponse,
  HarnessRunRequest,
  HarnessRunResponse,
  MarketEvent,
  MarketEventsResponse,
  NewsCrawlRequest,
  NewsCrawlResponse,
  NewsEvent,
  NewsEventsResponse,
  ProfitBacktestSummary,
  ReportGenerateRequest,
  RiskDiagnoseRequest,
  RiskDiagnoseResponse,
  RiskQueryRequest,
  RiskQueryResponse
} from "@/types";

const DEFAULT_API_BASE_URL = "http://localhost:8000";

function getApiBaseUrl() {
  return (process.env.NEXT_PUBLIC_API_BASE_URL || DEFAULT_API_BASE_URL).replace(/\/$/, "");
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${getApiBaseUrl()}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {})
    }
  });

  if (!response.ok) {
    const body = await response.text().catch(() => "");
    throw new Error(`API ${response.status} ${response.statusText}${body ? `: ${body}` : ""}`);
  }

  return response.json() as Promise<T>;
}

async function requestBlob(path: string, init?: RequestInit): Promise<{ blob: Blob; fileName: string }> {
  const response = await fetch(`${getApiBaseUrl()}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {})
    }
  });

  if (!response.ok) {
    const body = await response.text().catch(() => "");
    throw new Error(`API ${response.status} ${response.statusText}${body ? `: ${body}` : ""}`);
  }

  const disposition = response.headers.get("Content-Disposition") || "";
  const utf8Name = disposition.match(/filename\*=UTF-8''([^;]+)/)?.[1];
  const asciiName = disposition.match(/filename="?([^";]+)"?/)?.[1];
  const fileName = utf8Name
    ? decodeURIComponent(utf8Name)
    : asciiName || `risk-report-${Date.now()}.pdf`;
  return { blob: await response.blob(), fileName };
}

export async function queryRisk(params: RiskQueryRequest): Promise<RiskQueryResponse> {
  return requestJson<RiskQueryResponse>("/api/risk/query", {
    method: "POST",
    body: JSON.stringify(params)
  });
}

export async function diagnoseRisk(params: RiskDiagnoseRequest): Promise<RiskDiagnoseResponse> {
  return requestJson<RiskDiagnoseResponse>("/api/risk/diagnose", {
    method: "POST",
    body: JSON.stringify(params)
  });
}

export async function runHarness(params: HarnessRunRequest): Promise<HarnessRunResponse> {
  return requestJson<HarnessRunResponse>("/api/harness/run", {
    method: "POST",
    body: JSON.stringify(params)
  });
}

export async function getHarnessResult(taskId: string): Promise<HarnessRunResponse> {
  return requestJson<HarnessRunResponse>(`/api/harness/result/${taskId}`, {
    method: "GET"
  });
}

export async function getBacktestSummary(params: { province: string }): Promise<BacktestSummary> {
  const query = new URLSearchParams({ province: params.province });
  return requestJson<BacktestSummary>(`/api/backtest/summary?${query.toString()}`, {
    method: "GET"
  });
}

export async function getRecentBacktestSummary(params: {
  province?: string;
  rule_version?: string;
  start_date?: string;
  end_date?: string;
  limit_days?: number;
}): Promise<ProfitBacktestSummary> {
  const query = new URLSearchParams();
  if (params.province) {
    query.set("province", params.province);
  }
  if (params.rule_version) {
    query.set("rule_version", params.rule_version);
  }
  if (params.start_date) {
    query.set("start_date", params.start_date);
  }
  if (params.end_date) {
    query.set("end_date", params.end_date);
  }
  if (params.limit_days) {
    query.set("limit_days", String(params.limit_days));
  }
  return requestJson<ProfitBacktestSummary>(`/api/backtest/recent-summary?${query.toString()}`, {
    method: "GET"
  });
}

export async function runProfitEvaluation(params: {
  province: string;
  start_date: string;
  end_date: string;
  rule_version: string;
  timepoint?: string;
  backtest_mode?: string;
}): Promise<ProfitBacktestSummary> {
  return requestJson<ProfitBacktestSummary>("/api/backtest/run-profit-evaluation", {
    method: "POST",
    body: JSON.stringify(params)
  });
}

export async function getAgentLogs(params: { task_id: string }): Promise<AgentLogsResponse> {
  const query = new URLSearchParams({ task_id: params.task_id });
  return requestJson<AgentLogsResponse>(`/api/agent/logs?${query.toString()}`, {
    method: "GET"
  });
}

export async function generateReport(params: ReportGenerateRequest): Promise<{ blob: Blob; fileName: string }> {
  return requestBlob("/api/report/generate", {
    method: "POST",
    body: JSON.stringify(params)
  });
}

export async function getRecentAttributionHypotheses(params: {
  status?: string;
  limit?: number;
}): Promise<AttributionHypothesesResponse> {
  const query = new URLSearchParams();
  if (params.status) {
    query.set("status", params.status);
  }
  if (params.limit) {
    query.set("limit", String(params.limit));
  }
  return requestJson<AttributionHypothesesResponse>(`/api/attribution/hypotheses/recent?${query.toString()}`, {
    method: "GET"
  });
}

export async function runAttributionHypothesis(params: {
  context_id?: string;
  context?: Record<string, unknown>;
  error_case_ids?: string[];
  province?: string;
  limit?: number;
}): Promise<AttributionRunResponse> {
  return requestJson<AttributionRunResponse>("/api/attribution/run", {
    method: "POST",
    body: JSON.stringify(params)
  });
}

export async function getEvidenceContext(params: {
  province: string;
  start_date: string;
  end_date: string;
  factor?: string;
  factors?: string;
}): Promise<EvidenceContextResponse> {
  const query = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value) {
      query.set(key, value);
    }
  });
  return requestJson<EvidenceContextResponse>(`/api/evidence/context?${query.toString()}`, {
    method: "GET"
  });
}

export async function listMarketEvents(params: {
  province?: string;
  start_date?: string;
  end_date?: string;
  event_type?: string;
  importance?: string;
  factor?: string;
}): Promise<MarketEventsResponse> {
  const query = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value) {
      query.set(key, value);
    }
  });
  return requestJson<MarketEventsResponse>(`/api/market-events?${query.toString()}`, {
    method: "GET"
  });
}

export async function createMarketEvent(params: Partial<MarketEvent>): Promise<MarketEvent> {
  return requestJson<MarketEvent>("/api/market-events", {
    method: "POST",
    body: JSON.stringify(params)
  });
}

export async function crawlNews(params: NewsCrawlRequest): Promise<NewsCrawlResponse> {
  return requestJson<NewsCrawlResponse>("/api/evidence/news/crawl", {
    method: "POST",
    body: JSON.stringify(params)
  });
}

export async function listNews(params: {
  province?: string;
  start_date?: string;
  end_date?: string;
  keyword?: string;
  event_type?: string;
  factor?: string;
  importance?: string;
  verified_status?: string;
  limit?: number;
}): Promise<NewsEventsResponse> {
  const query = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") {
      query.set(key, String(value));
    }
  });
  return requestJson<NewsEventsResponse>(`/api/evidence/news?${query.toString()}`, {
    method: "GET"
  });
}

export async function getNews(newsId: string): Promise<NewsEvent> {
  return requestJson<NewsEvent>(`/api/evidence/news/${encodeURIComponent(newsId)}`, {
    method: "GET"
  });
}

export async function updateNews(newsId: string, params: Partial<NewsEvent>): Promise<{ news_id: string; updated: boolean; record: NewsEvent }> {
  return requestJson<{ news_id: string; updated: boolean; record: NewsEvent }>(`/api/evidence/news/${encodeURIComponent(newsId)}`, {
    method: "PATCH",
    body: JSON.stringify(params)
  });
}

export async function chatWithFengXiaoxian(params: FengXiaoxianChatRequest): Promise<FengXiaoxianChatResponse> {
  return requestJson<FengXiaoxianChatResponse>("/api/fengxiaoxian/chat", {
    method: "POST",
    body: JSON.stringify(params)
  });
}
