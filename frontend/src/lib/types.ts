import type { FeatureCollection, Geometry } from "geojson";

export interface CaseItem {
  case_id: string;
  site: string;
  county: string;
  state: string;
  label: "positive" | "negative_control";
  control_type?: string;
  lat: number;
  lon: number;
  date: string;
  cache_available: boolean;
  observation?: {
    date?: string;
    observed_at?: string;
    platform?: string;
    product?: string;
    scene_id?: string;
    point_method?: string;
  };
  reference?: {
    source?: string;
    source_url?: string;
    attribution?: string;
    license?: string;
    label_basis?: string;
  };
}

export interface Facility {
  facility_id: string;
  name: string;
  operator: string | null;
  lat: number;
  lon: number;
  emissions_mt_co2e: number | null;
  distance_m: number;
}

export interface PlumeCandidate {
  candidate_id: number;
  status: string;
  rejection_reason: string | null;
  wind_alignment_score: number;
  wind_deviation_degrees: number;
  plume_axis_bearing_degrees: number;
  downwind_bearing_degrees: number;
  wind_speed_m_s: number;
  origin_lat: number;
  origin_lon: number;
  area_m2: number;
  peak_delta_r: number;
  mean_delta_r: number;
  registry_status?: "UNREPORTED_GAP" | "REGISTERED_FACILITY";
  nearest_facility?: Facility | null;
  audit_radius_m?: number;
}

export interface AuditResponse {
  query: {
    lat: number;
    lon: number;
    requested_date: string;
  };
  scene: {
    target: {
      scene_id: string;
      acquired_at: string;
      cloud_cover_percent: number;
      mgrs_tile: string;
      processing_baseline: string;
    };
    baseline: {
      scene_id: string;
      acquired_at: string;
      cloud_cover_percent: number;
      mgrs_tile: string;
      processing_baseline: string;
    };
    valid_pixel_percent: number;
  };
  wind: {
    speed_m_s: number;
    direction_from_degrees: number;
    downwind_bearing_degrees: number;
    observed_at: string;
  };
  retrieval: {
    target_normalization: number;
    baseline_normalization: number;
    candidate_count: number;
  };
  verified_plumes: PlumeCandidate[];
  rejected_artifacts: PlumeCandidate[];
  candidate_geojson: FeatureCollection<Geometry, Record<string, unknown>>;
  nearby_epa_facilities: Facility[];
  overlays: {
    delta_r_png: string;
    rgb_png: string;
    bounds: [[number, number], [number, number], [number, number], [number, number]];
    crs: string;
  };
  scientific_limitations: string[];
  cache_hit: boolean;
  cache_key: string;
}

export interface BenchmarkSite {
  case_id: string;
  site: string;
  label: string;
  outcome: "TP" | "FP" | "TN" | "FN" | "NOT_EVALUABLE";
  predicted_positive: boolean;
  nearest_detection_distance_m: number | null;
  reference_date: string | null;
  sentinel_acquired_at: string | null;
  temporal_offset_days: number | null;
  reference?: {
    source?: string;
    source_url?: string;
  };
}

export interface BenchmarkResponse {
  benchmark_type: string;
  is_scientifically_validated: boolean;
  interpretation: string;
  reference_sources: string[];
  matching: {
    method: string;
    radius_m: number;
    maximum_positive_reference_date_offset_days: number;
  };
  counts: Record<"TP" | "FP" | "TN" | "FN", number>;
  total_cases: number;
  evaluated_cases: number;
  not_evaluable_cases: number;
  precision: number | null;
  recall: number | null;
  sites: BenchmarkSite[];
}
