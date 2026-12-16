import { useMemo } from "react";
import DeckGL from "@deck.gl/react";
import { WebMercatorViewport } from "@deck.gl/core";
import { HeatmapLayer } from "@deck.gl/aggregation-layers";
import { Map } from "react-map-gl/maplibre";
import "maplibre-gl/dist/maplibre-gl.css";
import { useDark } from "../../lib/theme";

export const MAP_STYLE = {
  light: "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json",
  dark: "https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json",
};

type Point = [number, number, number]; // lon, lat, count

function quantile(sorted: number[], q: number) {
  return sorted[Math.min(sorted.length - 1, Math.max(0, Math.floor(q * (sorted.length - 1))))];
}

/** Initial view covering the middle 96% of points, so one far-away trip does not zoom the map out. */
function initialView(points: Point[], width: number, height: number) {
  if (!points.length) return { longitude: 0, latitude: 20, zoom: 1.5 };
  const lons = points.map((p) => p[0]).sort((a, b) => a - b);
  const lats = points.map((p) => p[1]).sort((a, b) => a - b);
  const sw: [number, number] = [quantile(lons, 0.02), quantile(lats, 0.02)];
  const ne: [number, number] = [quantile(lons, 0.98), quantile(lats, 0.98)];
  if (sw[0] === ne[0] && sw[1] === ne[1]) return { longitude: sw[0], latitude: sw[1], zoom: 13 };
  const vp = new WebMercatorViewport({ width, height }).fitBounds([sw, ne], { padding: 40 });
  return { longitude: vp.longitude, latitude: vp.latitude, zoom: Math.min(vp.zoom, 15) };
}

export function RouteHeatmap({ points, height = 520 }: { points: Point[]; height?: number }) {
  const dark = useDark();
  const view = useMemo(() => initialView(points, Math.min(window.innerWidth, 1200), height), [points, height]);
  const layer = new HeatmapLayer<Point>({
    id: "routes",
    data: points,
    getPosition: (d) => [d[0], d[1]],
    // sqrt damps places where you stood still (many GPS samples in one cell).
    getWeight: (d) => Math.sqrt(d[2]),
    radiusPixels: 10,
    intensity: 1.2,
    threshold: 0.02,
    colorRange: [
      [33, 102, 172],
      [67, 147, 195],
      [146, 197, 222],
      [253, 219, 199],
      [244, 165, 130],
      [214, 96, 77],
    ],
  });
  return (
    <div className="map" style={{ height }}>
      <DeckGL key={`${view.longitude},${view.latitude}`} initialViewState={view} controller layers={[layer]}>
        <Map mapStyle={dark ? MAP_STYLE.dark : MAP_STYLE.light} />
      </DeckGL>
    </div>
  );
}
