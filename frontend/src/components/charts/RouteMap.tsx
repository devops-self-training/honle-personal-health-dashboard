import { Map, Source, Layer } from "react-map-gl/maplibre";
import "maplibre-gl/dist/maplibre-gl.css";
import { MAP_STYLE } from "../../lib/mapStyle";
import { useDark } from "../../lib/theme";

export function RouteMap({ coords, height = 360 }: { coords: [number, number][]; height?: number }) {
  const dark = useDark();
  if (coords.length < 2) return null;
  const lons = coords.map((c) => c[0]);
  const lats = coords.map((c) => c[1]);
  const bounds: [[number, number], [number, number]] = [
    [Math.min(...lons), Math.min(...lats)],
    [Math.max(...lons), Math.max(...lats)],
  ];
  return (
    <div className="map" style={{ height }}>
      <Map
        initialViewState={{ bounds, fitBoundsOptions: { padding: 32 } }}
        mapStyle={dark ? MAP_STYLE.dark : MAP_STYLE.light}
      >
        <Source id="route" type="geojson" data={{ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: coords } }}>
          <Layer id="route-line" type="line" paint={{ "line-color": "#ff5a1f", "line-width": 3.5 }} layout={{ "line-cap": "round", "line-join": "round" }} />
        </Source>
      </Map>
    </div>
  );
}
