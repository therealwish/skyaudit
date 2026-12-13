"use client";

import { useState } from "react";
import type { AuditResponse, PlumeCandidate } from "@/lib/types";

interface EvidenceCardProps {
  audit: AuditResponse | null;
  loading: boolean;
  error: string | null;
}

function formatUtc(value: string): string {
  return new Date(value).toISOString().replace("T", " ").replace(".000Z", " UTC").replace("Z", " UTC");
}

function formatCoordinates(latitude: number, longitude: number): string {
  return `${latitude.toFixed(5)}°, ${longitude.toFixed(5)}°`;
}

function CandidateEvidence({ candidate }: { candidate: PlumeCandidate }) {
  const registryStatus = candidate.registry_status;
  const registryLabel = registryStatus ?? "STATUS UNAVAILABLE";
  return (
    <article className="candidate-card">
      <div className="candidate-card-header">
        <div>
          <span className="eyebrow">CANDIDATE {String(candidate.candidate_id).padStart(2, "0")}</span>
          <h3>Wind-screened anomaly</h3>
        </div>
        <span className={`registry-pill ${registryStatus === "UNREPORTED_GAP" ? "gap" : registryStatus === "REGISTERED_FACILITY" ? "registered" : "unavailable"}`}>
          {registryLabel}
        </span>
      </div>
      <p className="candidate-disclaimer">
        Algorithmic SWIR candidate only — not an independently confirmed methane detection.
      </p>
      <div className="evidence-grid">
        <div>
          <span>WIND ALIGNMENT</span>
          <strong>{(candidate.wind_alignment_score * 100).toFixed(0)}%</strong>
        </div>
        <div>
          <span>AXIS DEVIATION</span>
          <strong>{candidate.wind_deviation_degrees.toFixed(1)}°</strong>
        </div>
        <div>
          <span>PLUME AREA</span>
          <strong>{candidate.area_m2.toLocaleString()} m²</strong>
        </div>
        <div>
          <span>PEAK ΔR</span>
          <strong>{candidate.peak_delta_r.toFixed(3)}</strong>
        </div>
      </div>
      <div className="origin-row">
        <span className="origin-mark" aria-hidden="true">↗</span>
        <div>
          <span>ESTIMATED UPWIND ORIGIN</span>
          <strong>{formatCoordinates(candidate.origin_lat, candidate.origin_lon)}</strong>
        </div>
      </div>
      {candidate.nearest_facility && (
        <div className="facility-context">
          <span>NEAREST REGISTRY CONTEXT</span>
          <strong>{candidate.nearest_facility.name}</strong>
          <small>
            {(candidate.nearest_facility.distance_m / 1000).toFixed(2)} km away
            {candidate.nearest_facility.operator ? ` · ${candidate.nearest_facility.operator}` : ""}
          </small>
          <small className="muted">
            Context only; proximity does not attribute the plume to this facility.
          </small>
        </div>
      )}
    </article>
  );
}

export default function EvidenceCard({ audit, loading, error }: EvidenceCardProps) {
  const [activeCandidate, setActiveCandidate] = useState(0);

  if (loading) {
    return (
      <div className="panel-state">
        <span className="loader-dot" />
        <strong>Running scene audit</strong>
        <span>Reading cached imagery and evidence…</span>
      </div>
    );
  }
  if (error) {
    return (
      <div className="error-card" role="alert">
        <strong>Audit unavailable</strong>
        <p>{error}</p>
      </div>
    );
  }
  if (!audit) {
    return <div className="panel-state">Select a site or enter coordinates to begin.</div>;
  }

  const candidate =
    audit.verified_plumes[Math.min(activeCandidate, Math.max(audit.verified_plumes.length - 1, 0))];

  return (
    <div className="evidence-stack">
      <div className="scene-summary">
        <div className="scene-heading">
          <span className="eyebrow">SENTINEL-2 TARGET SCENE</span>
          <span className={`cache-badge ${audit.cache_hit ? "cached" : ""}`}>
            {audit.cache_hit ? "CACHED" : "LIVE"}
          </span>
        </div>
        <strong className="scene-id">{audit.scene.target.scene_id}</strong>
        <div className="scene-meta">
          <span>{formatUtc(audit.scene.target.acquired_at)}</span>
          <span>{audit.scene.target.cloud_cover_percent.toFixed(1)}% cloud</span>
        </div>
        <div className="scene-baseline">
          <span>BASELINE</span>
          <span>{audit.scene.baseline.scene_id}</span>
        </div>
      </div>

      <div className="wind-strip">
        <div className="wind-icon" style={{ transform: `rotate(${audit.wind.downwind_bearing_degrees}deg)` }}>
          ↑
        </div>
        <div>
          <span>WIND SCREEN</span>
          <strong>
            {audit.wind.speed_m_s.toFixed(1)} m/s · downwind {audit.wind.downwind_bearing_degrees.toFixed(0)}°
          </strong>
          <small>Observed {formatUtc(audit.wind.observed_at)}</small>
        </div>
      </div>

      {audit.verified_plumes.length > 0 ? (
        <>
          {audit.verified_plumes.length > 1 && (
            <div className="candidate-tabs" aria-label="Select candidate">
              {audit.verified_plumes.map((item, index) => (
                <button
                  type="button"
                  key={item.candidate_id}
                  className={index === activeCandidate ? "active" : ""}
                  onClick={() => setActiveCandidate(index)}
                >
                  Candidate {String(item.candidate_id).padStart(2, "0")}
                </button>
              ))}
            </div>
          )}
          {candidate && <CandidateEvidence candidate={candidate} />}
        </>
      ) : (
        <div className="no-candidates">
          <span className="no-candidate-mark">—</span>
          <strong>No wind-screened candidates</strong>
          <p>
            {audit.retrieval.candidate_count} raw anomaly candidates were evaluated;
            none passed the wind-alignment screen.
          </p>
        </div>
      )}

      <div className="audit-counts">
        <div><strong>{audit.retrieval.candidate_count}</strong><span>raw candidates</span></div>
        <div><strong>{audit.verified_plumes.length}</strong><span>wind-screened</span></div>
        <div><strong>{audit.rejected_artifacts.length}</strong><span>rejected</span></div>
      </div>
      <p className="honesty-inline">
        “Verified” refers only to the project’s wind-screening rule; it does not mean ground-truth verified methane.
      </p>
    </div>
  );
}
