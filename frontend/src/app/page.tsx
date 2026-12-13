"use client";

import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import EvidenceCard from "@/components/EvidenceCard";
import HonestyPanel from "@/components/HonestyPanel";
import type { AuditResponse, BenchmarkResponse, CaseItem } from "@/lib/types";

const AuditMap = dynamic(() => import("@/components/AuditMap"), { ssr: false });
const API_BASE = (process.env.NEXT_PUBLIC_API_BASE ?? "http://127.0.0.1:8000").replace(/\/$/, "");

interface AuditTarget {
  label: string;
  lat: number;
  lon: number;
  date: string;
}

async function fetchJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, { signal, cache: "no-store" });
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const payload = (await response.json()) as { detail?: string };
      if (payload.detail) detail = payload.detail;
    } catch {
      // Keep the HTTP status as the surfaced error if the response is not JSON.
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export default function Home() {
  const [cases, setCases] = useState<CaseItem[]>([]);
  const [casesError, setCasesError] = useState<string | null>(null);
  const [selectedCaseId, setSelectedCaseId] = useState("");
  const [target, setTarget] = useState<AuditTarget | null>(null);
  const [audit, setAudit] = useState<AuditResponse | null>(null);
  const [auditError, setAuditError] = useState<string | null>(null);
  const [benchmark, setBenchmark] = useState<BenchmarkResponse | null>(null);
  const [benchmarkError, setBenchmarkError] = useState<string | null>(null);
  const [benchmarkLoading, setBenchmarkLoading] = useState(true);
  const [activeTab, setActiveTab] = useState<"evidence" | "benchmark">("evidence");
  const [showHeatmap, setShowHeatmap] = useState(true);
  const [showRgb, setShowRgb] = useState(false);
  const [customLat, setCustomLat] = useState("31.8079");
  const [customLon, setCustomLon] = useState("-103.6796");
  const [customDate, setCustomDate] = useState("2025-10-15");
  const [customError, setCustomError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchJson<{ cases: CaseItem[] }>("/api/cases", controller.signal)
      .then(({ cases: loadedCases }) => {
        setCases(loadedCases);
        const firstCached = loadedCases.find((item) => item.cache_available) ?? loadedCases[0];
        if (firstCached) {
          setSelectedCaseId(firstCached.case_id);
          setTarget({ label: firstCached.site, lat: firstCached.lat, lon: firstCached.lon, date: firstCached.date });
        }
      })
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setCasesError(error instanceof Error ? error.message : "Could not load cases.");
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    fetchJson<BenchmarkResponse>("/api/benchmark", controller.signal)
      .then(setBenchmark)
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setBenchmarkError(error instanceof Error ? error.message : "Could not load benchmark.");
      })
      .finally(() => setBenchmarkLoading(false));
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!target) return;
    const controller = new AbortController();
    const params = new URLSearchParams({
      lat: String(target.lat),
      lon: String(target.lon),
      date: target.date,
    });
    fetchJson<AuditResponse>(`/api/audit?${params.toString()}`, controller.signal)
      .then(setAudit)
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setAuditError(error instanceof Error ? error.message : "Could not complete the audit.");
      });
    return () => controller.abort();
  }, [target]);

  const activeCase = useMemo(
    () => cases.find((item) => item.case_id === selectedCaseId),
    [cases, selectedCaseId],
  );
  const currentAudit =
    target &&
    audit &&
    audit.query.lat === target.lat &&
    audit.query.lon === target.lon &&
    audit.query.requested_date === target.date
      ? audit
      : null;
  const auditLoading = Boolean(target && !currentAudit && !auditError);

  const selectCase = useCallback(
    (caseId: string) => {
      setSelectedCaseId(caseId);
      const item = cases.find((entry) => entry.case_id === caseId);
      if (item) {
        setCustomError(null);
        setAuditError(null);
        setTarget({ label: item.site, lat: item.lat, lon: item.lon, date: item.date });
      }
    },
    [cases],
  );

  function runCustomAudit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const latitude = Number(customLat);
    const longitude = Number(customLon);
    if (!Number.isFinite(latitude) || latitude < -90 || latitude > 90) {
      setCustomError("Latitude must be between −90 and 90.");
      return;
    }
    if (!Number.isFinite(longitude) || longitude < -180 || longitude > 180) {
      setCustomError("Longitude must be between −180 and 180.");
      return;
    }
    if (!customDate) {
      setCustomError("Choose a date for the audit.");
      return;
    }
    setSelectedCaseId("custom");
    setCustomError(null);
    setAuditError(null);
    setTarget({ label: "Custom area of interest", lat: latitude, lon: longitude, date: customDate });
  }

  const title = target?.label ?? "Permian Basin";

  return (
    <main className="app-shell">
      <header className="topbar">
        <Link className="brand" href="/" aria-label="SkyAudit home">
          <span className="brand-mark" aria-hidden="true"><i /><i /><i /></span>
          <span>SKY<span className="brand-light">AUDIT</span></span>
        </Link>
        <div className="topbar-context">
          <span className="live-indicator" />
          PERMIAN BASIN FIELD DESK
          <span className="topbar-divider">/</span>
          <span>EXPLORATORY METHANE SCREEN</span>
        </div>
        <div className="prototype-badge"><span /> RESEARCH PREVIEW</div>
      </header>

      <div className="workspace">
        <aside className="sidebar">
          <div className="sidebar-heading">
            <span className="eyebrow">AUDIT WORKSPACE</span>
            <h1>Scene explorer</h1>
            <p>Inspect a curated reference site or enter a custom area and date.</p>
          </div>

          <section className="sidebar-section">
            <label className="field-label" htmlFor="case-selector">CURATED CASES</label>
            <select
              id="case-selector"
              value={selectedCaseId}
              onChange={(event) => selectCase(event.target.value)}
              disabled={cases.length === 0}
            >
              {cases.length === 0 && <option value="">Loading sites…</option>}
              <optgroup label="Carbon Mapper plume observations">
                {cases.filter((item) => item.label === "positive").map((item) => (
                  <option value={item.case_id} key={item.case_id}>
                    {item.county} County, {item.state} · {item.date}
                  </option>
                ))}
              </optgroup>
              <optgroup label="Land-use controls">
                {cases.filter((item) => item.label === "negative_control").map((item) => (
                  <option value={item.case_id} key={item.case_id}>
                    {item.site} · {item.date}
                  </option>
                ))}
              </optgroup>
              <option value="custom">Custom coordinates…</option>
            </select>
            {casesError && <p className="form-error" role="alert">{casesError}</p>}
            <div className="selected-case">
              <span className={`case-label ${activeCase?.label === "positive" ? "positive" : "control"}`}>
                {activeCase?.label === "positive" ? "REFERENCE PLUME" : activeCase ? "LAND-USE CONTROL" : "CUSTOM ROI"}
              </span>
              <strong>{activeCase?.site ?? (selectedCaseId === "custom" ? title : "Select a case")}</strong>
              <span>{activeCase?.county ? `${activeCase.county} County · ` : ""}{target?.date ?? "—"}</span>
            </div>
          </section>

          <div className="sidebar-rule" />
          <section className="sidebar-section">
            <div className="section-title-row">
              <span className="field-label">CUSTOM AUDIT</span>
              <span className="optional-label">LAT / LON / DATE</span>
            </div>
            <form className="custom-form" onSubmit={runCustomAudit}>
              <div className="coordinate-fields">
                <label>
                  <span>LATITUDE</span>
                  <input type="number" min="-90" max="90" step="any" value={customLat} onChange={(event) => setCustomLat(event.target.value)} required />
                </label>
                <label>
                  <span>LONGITUDE</span>
                  <input type="number" min="-180" max="180" step="any" value={customLon} onChange={(event) => setCustomLon(event.target.value)} required />
                </label>
              </div>
              <label className="date-field">
                <span>REQUESTED DATE</span>
                <input type="date" value={customDate} onChange={(event) => setCustomDate(event.target.value)} required />
              </label>
              {customError && <p className="form-error" role="alert">{customError}</p>}
              <button className="primary-button" type="submit" disabled={auditLoading}>
                <span aria-hidden="true">⌕</span>
                Run area audit
                <span className="button-arrow" aria-hidden="true">↗</span>
              </button>
            </form>
          </section>

          <div className="sidebar-rule" />
          <section className="sidebar-section layer-controls">
            <span className="field-label">MAP LAYERS</span>
            <label className="toggle-row">
              <span className="toggle-swatch heat-swatch" />
              <span><strong>ΔR heatmap</strong><small>SWIR anomaly response</small></span>
              <input type="checkbox" checked={showHeatmap} onChange={(event) => setShowHeatmap(event.target.checked)} aria-label="Show ΔR heatmap overlay" />
            </label>
            <label className="toggle-row">
              <span className="toggle-swatch rgb-swatch" />
              <span><strong>Sentinel-2 RGB</strong><small>Natural-color scene</small></span>
              <input type="checkbox" checked={showRgb} onChange={(event) => setShowRgb(event.target.checked)} aria-label="Show Sentinel-2 RGB overlay" />
            </label>
          </section>

          <div className="sidebar-spacer" />
          <div className="sidebar-footer">
            <span className="footer-orbit" aria-hidden="true">◎</span>
            <p>Decision support research only.<br /><strong>Not a leak confirmation tool.</strong></p>
          </div>
        </aside>

        <section className="map-column" aria-label="Audit map">
          <div className="map-toolbar">
            <div className="map-toolbar-title">
              <span className="eyebrow">CURRENT AREA</span>
              <strong>{title}</strong>
            </div>
            <div className="map-toolbar-meta">
              <span className="scene-status"><i /> {auditLoading ? "PROCESSING" : currentAudit ? "SCENE READY" : "AWAITING SCENE"}</span>
              {currentAudit && <span>{currentAudit.scene.valid_pixel_percent.toFixed(1)}% valid pixels</span>}
            </div>
          </div>
          <AuditMap audit={currentAudit} showHeatmap={showHeatmap} showRgb={showRgb} />
          <div className="map-bottomline">
            <span>{currentAudit ? `Target: ${currentAudit.scene.target.acquired_at.slice(0, 10)} UTC` : "Satellite imagery will appear after the audit loads"}</span>
            <span>Not a real-time emissions monitor</span>
          </div>
        </section>

        <aside className="evidence-drawer">
          <div className="drawer-heading">
            <div><span className="eyebrow">AUDIT OUTPUT</span><h2>Evidence review</h2></div>
            {currentAudit && <span className="drawer-count">{currentAudit.verified_plumes.length} CANDIDATE{currentAudit.verified_plumes.length === 1 ? "" : "S"}</span>}
          </div>
          <div className="drawer-tabs" role="tablist" aria-label="Evidence and benchmark views">
            <button type="button" role="tab" aria-selected={activeTab === "evidence"} className={activeTab === "evidence" ? "active" : ""} onClick={() => setActiveTab("evidence")}>Evidence</button>
            <button type="button" role="tab" aria-selected={activeTab === "benchmark"} className={activeTab === "benchmark" ? "active" : ""} onClick={() => setActiveTab("benchmark")}>Honesty &amp; benchmark</button>
          </div>
          <div className="drawer-scroll">
            {activeTab === "evidence" ? (
              <EvidenceCard audit={currentAudit} loading={auditLoading} error={auditError} />
            ) : (
              <HonestyPanel benchmark={benchmark} cases={cases} loading={benchmarkLoading} error={benchmarkError} />
            )}
          </div>
        </aside>
      </div>
    </main>
  );
}
