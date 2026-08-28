"""
plot_woredas_in_stats_map.py
─────────────────────────────
Plot a spatial map of Ethiopia's woredas, highlighting in blue the woredas
listed in woredas_in_stats.csv (matched on adm3_pcode) against the
manual_zones_woredas shapefile. Woredas NOT in the list are shown in grey.

Map settings mirror plot_clim_onset_map_diagnose.py exactly:
  - Country boundary via Natural Earth (cartopy-style, with pyogrio fallback)
  - Extent from country_gdf.total_bounds (minx, miny, maxx, maxy)
  - figsize=(6, 6)
  - Luminance-based edge colours (black/white) for filled polygons
  - Grey #d3d3d3 for the "not highlighted" woredas
  - Dashed grid, Longitude/Latitude axis labels
  - tight_layout + savefig(dpi=150)

Usage
-----
  python plot_woredas_in_stats_map.py \
      --csv woredas_in_stats.csv \
      --shp manual_zones_woredas.shp \
      --out woredas_in_stats_map.png
"""

import argparse
from pathlib import Path
import numpy as np
import pandas as pd
import geopandas as gpd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

# ── CLI ───────────────────────────────────────────────────────────────────────
parser = argparse.ArgumentParser()
parser.add_argument('--csv', default='woredas_in_stats.csv',
                     help='CSV listing woredas to highlight (needs an adm3_pcode column).')
parser.add_argument('--shp', default='manual_zones_woredas.shp')
parser.add_argument('--boundary', default=None,
                     help='Path to Country_Boundary.shp. If not provided, '
                          'falls back to Natural Earth 110m built-in.')
parser.add_argument('--out', default='woredas_in_stats_map.png')
parser.add_argument('--highlight-color', default='#3182bd',
                     help="Blue used for highlighted woredas (default: matplotlib Blues mid-tone).")
parser.add_argument('--highlight-label', default='In stats',
                     help='Legend label for the highlighted woredas.')
parser.add_argument('--other-label', default='Not in stats',
                     help='Legend label for the non-highlighted woredas.')
args = parser.parse_args()

# ── Country boundary — mirrors plot_clim_onset_map_diagnose.py ───────────────
if args.boundary and Path(args.boundary).exists():
    country_gdf = gpd.read_file(args.boundary).to_crs('EPSG:4326')
else:
    try:
        import cartopy.io.shapereader as shpreader
        ne_path = shpreader.natural_earth(
            resolution='10m', category='cultural', name='admin_0_countries'
        )
        geom = None
        for country in shpreader.Reader(ne_path).records():
            if country.attributes['NAME'] == 'Ethiopia':
                geom = country.geometry
                break
        country_gdf = gpd.GeoDataFrame(geometry=[geom], crs='EPSG:4326')
    except Exception:
        # Final fallback: pyogrio naturalearth_lowres (110m, always available)
        import pyogrio
        ne_lowres = Path(pyogrio.__file__).parent / 'tests/fixtures/naturalearth_lowres/naturalearth_lowres.shp'
        world = gpd.read_file(ne_lowres)
        country_gdf = world[world['name'] == 'Ethiopia'].to_crs('EPSG:4326')

# ── Map extent — exactly as plot_clim_onset_map_diagnose.py ──────────────────
minx, miny, maxx, maxy = country_gdf.total_bounds

# ── Woreda geometries ─────────────────────────────────────────────────────────
woredas = gpd.read_file(args.shp).to_crs('EPSG:4326')[['adm3_pcode', 'adm3_name', 'geometry']].copy()

# ── Woredas to highlight ──────────────────────────────────────────────────────
stats_df = pd.read_csv(args.csv)
stats_codes = set(stats_df['adm3_pcode'].astype(str))

woredas['in_stats'] = woredas['adm3_pcode'].astype(str).isin(stats_codes)

# ── Diagnostic: shapefile vs csv pcode mismatch ───────────────────────────────
shp_codes = set(woredas['adm3_pcode'].astype(str))
missing_from_shp = stats_codes - shp_codes   # listed in csv but no polygon found
n_highlighted = int(woredas['in_stats'].sum())

print(f"[diagnostic] shapefile has {len(shp_codes)} woredas, "
      f"csv lists {len(stats_codes)} woredas to highlight.")
print(f"[diagnostic] {n_highlighted} / {len(shp_codes)} woredas matched and will be highlighted blue.")
if missing_from_shp:
    print(f"[diagnostic]   -> {len(missing_from_shp)} csv pcodes have NO match in the shapefile "
          f"(ignored): {sorted(missing_from_shp)[:20]}{' ...' if len(missing_from_shp) > 20 else ''}")

# ── Figure — figsize=(6,6) as plot_clim_onset_map_diagnose.py ────────────────
fig, ax = plt.subplots(figsize=(6, 6))

# country_gdf.boundary.plot(ax=ax, linewidth=0.5, edgecolor='black')
country_gdf.boundary.plot(ax=ax, linewidth=0.5, edgecolor='black')

highlighted = woredas[woredas['in_stats']]
other = woredas[~woredas['in_stats']]

# Grey for the non-highlighted woredas — same #d3d3d3 as the "missing data" fill
if not other.empty:
    other.plot(ax=ax, color='#d3d3d3', edgecolor='none', zorder=1)

# Blue-filled highlighted woredas with luminance-based edge colour
if not highlighted.empty:
    face_rgba = np.array(matplotlib.colors.to_rgba(args.highlight_color))
    lum = 0.299 * face_rgba[0] + 0.587 * face_rgba[1] + 0.114 * face_rgba[2]
    edge_color = 'black' if lum > 0.5 else 'white'
    highlighted.plot(ax=ax, color=args.highlight_color,
                      edgecolor=edge_color, linewidth=0.2, zorder=2)

# styling — minx/maxx/miny/maxy extent, dashed grid, axis labels
ax.set_xlim(minx, maxx)
ax.set_ylim(miny, maxy)
ax.set_xlabel('Longitude')
ax.set_ylabel('Latitude')
ax.grid(True, linestyle='--', linewidth=0.4, color='gray', alpha=0.5)
ax.set_title('Woredas in stats', fontsize=10, pad=6)

# Legend instead of a colorbar (binary highlight, not a continuous variable)
legend_handles = [
    Patch(facecolor=args.highlight_color, edgecolor='black', linewidth=0.4, label=args.highlight_label),
    Patch(facecolor='#d3d3d3', edgecolor='black', linewidth=0.4, label=args.other_label),
]
ax.legend(handles=legend_handles, loc='lower left', fontsize=8, frameon=True)

plt.tight_layout()
plt.savefig(args.out, dpi=150)
plt.close()
print(f"Map saved: {args.out}")
