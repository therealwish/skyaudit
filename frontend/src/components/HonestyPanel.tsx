"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { BenchmarkResponse, CaseItem } from "@/lib/types";

interface HonestyPanelProps {
  benchmark: BenchmarkResponse | null;
  cases: CaseItem[];
  loading: boolean;
  error: string | null;
}

const OUTCOME_COLORS: Record<string, string> = {
  TP: "#77b89f",
  FP: "#e49a55",
  TN: "#6394a1",
  FN: "#cf7171",
};

function metric(value: number | null): string {
  return value === null ? "—" : `${(value * 100).toFixed(0)}%`;
}

export default function HonestyPanel({ benchmark, cases, loading, error }: HonestyPanelProps) {
  if (loading) {
    return <div className="panel-state">Loading cached benchmark results…</div>;
  }
  if (error) {
    return (
      <div className="error-card" role="alert">
        <strong>Benchmark unavailable</strong>
        <p>{error}</p>
      </div>
    );
  }
  if (!benchmark) {
    return <div className="panel-state">Benchmark results are not available.</div>;
  }

  const chartData = Object.entries(benchmark.counts).map(([outcome, count]) => ({
    outcome,
    count,
    fill: OUTCOME_COLORS[outcome],
  }));
  const caseNames = new Map(cases.map((item) => [item.case_id, item.site]));

  return (
    <div className="benchmark-content">
      <div className="benchmark-warning">
        <span className="warning-icon">!</span>
        <div>
          <strong>Exploratory screen — not validated</strong>
          <p>
            Positive observations and Sentinel-2 scenes can be days apart. Controls are
            not confirmed methane-free, and a wind-screened anomaly is not a confirmed leak.
          </p>
        </div>
      </div>
      <div className="metric-cards">
        <div className="metric-card">
          <span>PRECISION</span>
          <strong>{metric(benchmark.precision)}</strong>
        </div>
        <div className="metric-card">
          <span>RECALL</span>
          <strong>{metric(benchmark.recall)}</strong>
        </div>
        <div className="metric-card">
          <span>EVALUATED</span>
          <strong>{benchmark.evaluated_cases}<small>/{benchmark.total_cases}</small></strong>
        </div>
      </div>

      <div className="chart-card">
        <div className="chart-heading">
          <strong>Confusion counts</strong>
          <span>{benchmark.not_evaluable_cases} not evaluable</span>
        </div>
        <div className="benchmark-chart">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={chartData} margin={{ top: 10, right: 12, bottom: 0, left: -18 }}>
              <CartesianGrid stroke="#283538" strokeDasharray="3 4" vertical={false} />
              <XAxis dataKey="outcome" axisLine={false} tickLine={false} tick={{ fill: "#91a3a1", fontSize: 11 }} />
              <YAxis allowDecimals={false} axisLine={false} tickLine={false} tick={{ fill: "#91a3a1", fontSize: 10 }} />
              <Tooltip
                cursor={{ fill: "#253235" }}
                contentStyle={{ background: "#111b1e", border: "1px solid #334347", borderRadius: 8 }}
                labelStyle={{ color: "#e7eeea" }}
                itemStyle={{ color: "#e7eeea" }}
              />
              <Bar dataKey="count" radius={[4, 4, 0, 0]}>
                {chartData.map((item) => <Cell key={item.outcome} fill={item.fill} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
        <div className="chart-key">
          {chartData.map((item) => (
            <span key={item.outcome}>
              <i style={{ backgroundColor: item.fill }} />
              {item.outcome} <b>{item.count}</b>
            </span>
          ))}
        </div>
      </div>

      <div className="benchmark-rule">
        <span>SCORING RULE</span>
        <p>
          Candidate origin within {benchmark.matching.radius_m} m of the site;
          positive reference within ±{benchmark.matching.maximum_positive_reference_date_offset_days} days.
        </p>
      </div>

      <div className="site-results">
        <div className="site-results-heading">
          <strong>Case outcomes</strong>
          <span>{benchmark.total_cases} curated sites</span>
        </div>
        {benchmark.sites.map((site) => (
          <div className="site-result-row" key={site.case_id}>
            <div className="site-result-name">
              <span className={`outcome-dot ${site.outcome.toLowerCase()}`} />
              <div>
                <strong>{caseNames.get(site.case_id) ?? site.site}</strong>
                <small>
                  {site.temporal_offset_days === null
                    ? "Control site"
                    : `${site.temporal_offset_days} day scene offset`}
                </small>
              </div>
            </div>
            <span className={`outcome-label ${site.outcome.toLowerCase()}`}>{site.outcome}</span>
          </div>
        ))}
      </div>

      <div className="limitations-block">
        <span className="eyebrow">KNOWN LIMITATIONS</span>
        <ul>
          <li>20 m Sentinel-2 SWIR pixels can miss weak or small methane sources.</li>
          <li>Clouds, bright surfaces, moisture, flares, and viewing geometry can create omissions or false positives.</li>
          <li>Wind alignment is a heuristic, not proof of transport or source attribution.</li>
          <li>No nearby GHGRP record does not establish an unreported emission.</li>
        </ul>
      </div>

      <div className="sources-block">
        <span className="eyebrow">REFERENCE SOURCES</span>
        <p>Carbon Mapper plume observations · EIA-860 solar sites · OpenStreetMap land-use controls</p>
      </div>
    </div>
  );
}
