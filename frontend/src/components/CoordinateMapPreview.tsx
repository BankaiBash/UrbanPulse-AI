import { useEffect, useRef } from 'react';
import L from 'leaflet';
import type { CoordinatePoint } from '../types/pipeline';

interface Props {
  points: CoordinatePoint[];
  bounds?: {
    min_lat: number;
    max_lat: number;
    min_lon: number;
    max_lon: number;
  } | null;
  storageCrs: string;
  metricCrs: string;
}

export function CoordinateMapPreview({ points, bounds, storageCrs, metricCrs }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);

  useEffect(() => {
    if (!containerRef.current) return;
    if (!mapRef.current) {
      mapRef.current = L.map(containerRef.current, {
        center: [22.5726, 88.3639],
        zoom: 11,
        zoomControl: true,
        attributionControl: true,
      });

      L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {
        attribution: '&copy; OpenStreetMap contributors &copy; CARTO',
        subdomains: 'abcd',
        maxZoom: 18,
      }).addTo(mapRef.current);
    }

    const map = mapRef.current;
    // Clear existing overlays except tile layers
    map.eachLayer((layer) => {
      if (!(layer instanceof L.TileLayer)) {
        map.removeLayer(layer);
      }
    });

    if (bounds) {
      const rect = L.rectangle(
        [
          [bounds.min_lat, bounds.min_lon],
          [bounds.max_lat, bounds.max_lon],
        ],
        {
          color: '#3B82F6',
          weight: 1.5,
          dashArray: '4 4',
          fillColor: '#3B82F6',
          fillOpacity: 0.06,
        },
      ).addTo(map);
      rect.bindTooltip('Configured Kolkata Bounds', { direction: 'top' });
    }

    const markerCoords: [number, number][] = [];
    points.forEach((pt) => {
      markerCoords.push([pt.latitude, pt.longitude]);
      const marker = L.circleMarker([pt.latitude, pt.longitude], {
        radius: 7,
        color: '#090E17',
        weight: 1.5,
        fillColor: '#22D3EE',
        fillOpacity: 0.9,
      }).addTo(map);
      marker.bindPopup(
        `<div style="font-family:Inter,sans-serif;font-size:12px;color:#0f172a;">
          <strong>${pt.location_name}</strong><br/>
          Lat: ${pt.latitude.toFixed(4)}<br/>
          Lon: ${pt.longitude.toFixed(4)}<br/>
          Records: ${pt.record_count.toLocaleString()}
        </div>`,
      );
    });

    if (bounds) {
      map.fitBounds(
        [
          [bounds.min_lat, bounds.min_lon],
          [bounds.max_lat, bounds.max_lon],
        ],
        { padding: [20, 20] },
      );
    } else if (markerCoords.length > 0) {
      map.fitBounds(markerCoords, { padding: [30, 30], maxZoom: 13 });
    }

    return () => {
      // Keep instance alive across re-renders; cleanup on unmount handled below
    };
  }, [points, bounds]);

  useEffect(() => {
    return () => {
      mapRef.current?.remove();
      mapRef.current = null;
    };
  }, []);

  return (
    <div className="relative w-full h-[290px] rounded-[6px] overflow-hidden border border-borderSubtle bg-inset">
      <div ref={containerRef} className="w-full h-full z-0" />
      <div className="absolute bottom-2 left-2 z-[400] px-2 py-1 rounded-[4px] bg-canvas/90 border border-borderSubtle font-mono text-[10px] text-[#94A3B8]">
        Display: {storageCrs} &nbsp;|&nbsp; Metric Calc: {metricCrs}
      </div>
    </div>
  );
}
