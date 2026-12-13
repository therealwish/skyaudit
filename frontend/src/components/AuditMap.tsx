"use client";

import { useEffect, useRef, useState } from "react";
import {
  AttributionControl,
  Map as MapLibreMap,
  Marker as MapLibreMarker,
  NavigationControl,
  setWorkerUrl,
} from "maplibre-gl";
import type { Feature, FeatureCollection, Polygon, Position } from "geojson";
import type { AuditResponse } from "@/lib/types";

interface AuditMapProps {
  audit: AuditResponse | null;
  showHeatmap: boolean;
  showRgb: boolean;
}

const INITIAL_CENTER: [number, number] = [-103.6796, 31.8079];
setWorkerUrl("/maplibre-gl-worker.mjs");

function destination(
  longitude: number,
  latitude: number,
  bearingDegrees: number,
  distanceMeters: number,
): [number, number] {
  const angularDistance = distanceMeters / 6_371_000;
  const bearing = (bearingDegrees * Math.PI) / 180;
  const lat1 = (latitude * Math.PI) / 180;
  const lon1 = (longitude * Math.PI) / 180;
  const lat2 = Math.asin(
    Math.sin(lat1) * Math.cos(angularDistance) +
      Math.cos(lat1) * Math.sin(angularDistance) * Math.cos(bearing),
  );
  const lon2 =
    lon1 +
    Math.atan2(
      Math.sin(bearing) * Math.sin(angularDistance) * Math.cos(lat1),
      Math.cos(angularDistance) - Math.sin(lat1) * Math.sin(lat2),
    );
  return [(lon2 * 180) / Math.PI, (lat2 * 180) / Math.PI];
}

function makeRadiusFeature(
  longitude: number,
  latitude: number,
  radiusMeters: number,
): Feature<Polygon> {
  const ring: Position[] = [];
  for (let bearing = 0; bearing <= 360; bearing += 6) {
    ring.push(destination(longitude, latitude, bearing, radiusMeters));
  }
  return {
    type: "Feature",
    properties: {},
    geometry: { type: "Polygon", coordinates: [ring] },
  };
}

function makeWindArrow(bearing: number): HTMLDivElement {
  const element = document.createElement("div");
  element.className = "wind-arrow";
  element.setAttribute("role", "img");
  element.setAttribute("aria-label", `Downwind direction ${bearing.toFixed(0)} degrees`);
  element.innerHTML = "<span>↑</span>";
  return element;
}

function makeFacilityMarker(facilityName: string): HTMLDivElement {
  const element = document.createElement("div");
  element.className = "facility-marker";
  element.title = facilityName;
  element.setAttribute("role", "img");
  element.setAttribute("aria-label", `EPA facility: ${facilityName}`);
  return element;
}

export default function AuditMap({ audit, showHeatmap, showRgb }: AuditMapProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const markersRef = useRef<MapLibreMarker[]>([]);
  const [mapReady, setMapReady] = useState(false);
  const [mapError, setMapError] = useState<string | null>(null);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = new MapLibreMap({
      container: containerRef.current,
      style: {
        version: 8,
        sources: {
          openstreetmap: {
            type: "raster",
            tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
            tileSize: 256,
            attribution: "© OpenStreetMap contributors",
          },
        },
        layers: [
          {
            id: "openstreetmap",
            type: "raster",
            source: "openstreetmap",
          },
        ],
      },
      center: INITIAL_CENTER,
      zoom: 12.5,
      attributionControl: false,
    });
    mapRef.current = map;
    map.addControl(new NavigationControl({ showCompass: true }), "top-right");
    map.addControl(new AttributionControl({ compact: true }), "bottom-right");
    map.on("load", () => setMapReady(true));
    map.on("error", (event) => {
      if (event.error) setMapError(event.error.message);
    });

    return () => {
      markersRef.current.forEach((marker) => marker.remove());
      markersRef.current = [];
      map.remove();
      mapRef.current = null;
      setMapReady(false);
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady || !audit) return;

    map.flyTo({
      center: [audit.query.lon, audit.query.lat],
      zoom: 13,
      duration: 700,
    });
    map.resize();
    markersRef.current.forEach((marker) => marker.remove());
    markersRef.current = [];

    const oldLayers = [
      "audit-heatmap",
      "audit-rgb",
      "audit-radius-fill",
      "audit-radius-line",
      "candidate-fill",
      "candidate-line",
      "query-point",
      "facility-points",
    ];
    oldLayers.forEach((id) => {
      if (map.getLayer(id)) map.removeLayer(id);
    });
    [
      "audit-heatmap-source",
      "audit-rgb-source",
      "audit-radius-source",
      "candidate-source",
      "query-source",
      "facility-source",
    ].forEach((id) => {
      if (map.getSource(id)) map.removeSource(id);
    });

    map.addSource("audit-rgb-source", {
      type: "image",
      url: audit.overlays.rgb_png,
      coordinates: audit.overlays.bounds,
    });
    map.addLayer({
      id: "audit-rgb",
      type: "raster",
      source: "audit-rgb-source",
      layout: { visibility: "none" },
      paint: { "raster-opacity": 0.88 },
    });
    map.addSource("audit-heatmap-source", {
      type: "image",
      url: audit.overlays.delta_r_png,
      coordinates: audit.overlays.bounds,
    });
    map.addLayer({
      id: "audit-heatmap",
      type: "raster",
      source: "audit-heatmap-source",
      layout: { visibility: "none" },
      paint: { "raster-opacity": 0.88 },
    });

    const radiusFeature = makeRadiusFeature(audit.query.lon, audit.query.lat, 500);
    map.addSource("audit-radius-source", {
      type: "geojson",
      data: radiusFeature,
    });
    map.addLayer({
      id: "audit-radius-fill",
      type: "fill",
      source: "audit-radius-source",
      paint: { "fill-color": "#f0a54b", "fill-opacity": 0.08 },
    });
    map.addLayer({
      id: "audit-radius-line",
      type: "line",
      source: "audit-radius-source",
      paint: {
        "line-color": "#f0a54b",
        "line-width": 1.5,
        "line-dasharray": [2, 2],
      },
    });

    map.addSource("candidate-source", {
      type: "geojson",
      data: audit.candidate_geojson as FeatureCollection,
    });
    map.addLayer({
      id: "candidate-fill",
      type: "fill",
      source: "candidate-source",
      paint: {
        "fill-color": [
          "match",
          ["get", "status"],
          "VERIFIED_PLUME",
          "#e9954f",
          "REJECTED_ARTIFACT",
          "#a5b2ae",
          "#79998c",
        ],
        "fill-opacity": 0.34,
      },
    });
    map.addLayer({
      id: "candidate-line",
      type: "line",
      source: "candidate-source",
      paint: {
        "line-color": [
          "match",
          ["get", "status"],
          "VERIFIED_PLUME",
          "#da7e35",
          "REJECTED_ARTIFACT",
          "#788781",
          "#567b6e",
        ],
        "line-width": 1,
      },
    });

    const query: Feature = {
      type: "Feature",
      properties: {},
      geometry: {
        type: "Point",
        coordinates: [audit.query.lon, audit.query.lat],
      },
    };
    map.addSource("query-source", { type: "geojson", data: query });
    map.addLayer({
      id: "query-point",
      type: "circle",
      source: "query-source",
      paint: {
        "circle-radius": 5,
        "circle-color": "#f3bd72",
        "circle-stroke-color": "#17211d",
        "circle-stroke-width": 2,
      },
    });

    const facilities: FeatureCollection = {
      type: "FeatureCollection",
      features: audit.nearby_epa_facilities.map((facility) => ({
        type: "Feature",
        properties: { name: facility.name, facility_id: facility.facility_id },
        geometry: { type: "Point", coordinates: [facility.lon, facility.lat] },
      })),
    };
    map.addSource("facility-source", { type: "geojson", data: facilities });
    map.addLayer({
      id: "facility-points",
      type: "circle",
      source: "facility-source",
      paint: {
        "circle-radius": 5,
        "circle-color": "#70bbd1",
        "circle-stroke-color": "#10232b",
        "circle-stroke-width": 1.5,
      },
    });

    const arrow = new MapLibreMarker({
      element: makeWindArrow(audit.wind.downwind_bearing_degrees),
      anchor: "center",
      rotation: audit.wind.downwind_bearing_degrees,
      rotationAlignment: "map",
    })
      .setLngLat([audit.query.lon, audit.query.lat])
      .addTo(map);
    markersRef.current.push(arrow);

    audit.nearby_epa_facilities.forEach((facility) => {
      const marker = new MapLibreMarker({
        element: makeFacilityMarker(facility.name),
        anchor: "bottom",
      })
        .setLngLat([facility.lon, facility.lat])
        .addTo(map);
      markersRef.current.push(marker);
    });
  }, [audit, mapReady]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapReady) return;
    if (map.getLayer("audit-heatmap")) {
      map.setLayoutProperty("audit-heatmap", "visibility", showHeatmap ? "visible" : "none");
    }
    if (map.getLayer("audit-rgb")) {
      map.setLayoutProperty("audit-rgb", "visibility", showRgb ? "visible" : "none");
    }
  }, [audit, mapReady, showHeatmap, showRgb]);

  return (
    <div className="map-frame">
      <div ref={containerRef} className="audit-map" aria-label="Satellite audit map" />
      {mapError && (
        <div className="map-error" role="status">
          Map tile notice: {mapError}
        </div>
      )}
      {!audit && (
        <div className="map-wait-state">
          <span className="loader-dot" />
          <span>Waiting for audit imagery</span>
        </div>
      )}
      {audit && (
        <>
          <div className="map-title-card">
            <span className="map-card-kicker">AREA OF INTEREST</span>
            <strong>
              {Math.abs(audit.query.lat).toFixed(4)}° {audit.query.lat >= 0 ? "N" : "S"},{" "}
              {Math.abs(audit.query.lon).toFixed(4)}° {audit.query.lon >= 0 ? "E" : "W"}
            </strong>
            <span>{audit.scene.target.mgrs_tile} · 500 m query radius</span>
          </div>
          <div className="map-legend" aria-label="Map legend">
            <span><i className="legend-verified" /> Wind-screened candidate</span>
            <span><i className="legend-rejected" /> Rejected artifact</span>
            <span><i className="legend-facility" /> EPA GHGRP facility</span>
          </div>
          <div className="map-credit">Sentinel-2 · {audit.overlays.crs}</div>
        </>
      )}
    </div>
  );
}
