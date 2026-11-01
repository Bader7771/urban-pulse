"""Run from any directory: python scripts/process_landsat.py --help."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.app.landsat import process_scene


def main():
    parser = argparse.ArgumentParser(description="Process locally downloaded Landsat 8/9 Collection 2 L2SP for a documented Meknes or Fes study area.")
    parser.add_argument("--city",choices=["meknes","fes"],default="meknes",help="Target study area; source boundary must match it")
    parser.add_argument("--scene-dir", required=True, help="Extracted USGS scene folder containing original uint16 bands and MTL")
    parser.add_argument("--mtl", dest="mtl_path", help="Explicit MTL JSON/text path when autodetection is ambiguous")
    parser.add_argument("--boundary", dest="boundary_path", required=True, help="Attributed WGS84 polygon FeatureCollection; see docs/LANDSAT_PIPELINE.md")
    parser.add_argument("--output-dir", required=True, help="Output root; creates a new product-ID subdirectory, never overwrites")
    parser.add_argument("--catalog", dest="catalog_path", help="Existing/new catalog JSON; required except --test-fixture")
    parser.add_argument("--target-crs", default="EPSG:32630", help="Projected metre CRS, default UTM zone 30N")
    parser.add_argument("--resolution", type=float, default=30)
    parser.add_argument("--min-coverage", type=float, default=0.95, help="Minimum fraction of study pixel centers covered by scene")
    parser.add_argument("--min-valid-percent", type=float, default=1.0)
    parser.add_argument("--lst-min", type=float, default=-80)
    parser.add_argument("--lst-max", type=float, default=80)
    parser.add_argument("--resampling", choices=["nearest", "bilinear"], default="nearest")
    parser.add_argument("--replace-year", action="store_true", help="Explicitly replace catalog acquisition for this year; retains old output files")
    parser.add_argument("--test-fixture", action="store_true", help="Tag outputs synthetic-test-fixture and prohibit catalog registration")
    args = vars(parser.parse_args())
    args["lst_range"] = (args.pop("lst_min"), args.pop("lst_max"))
    try:
        result = process_scene(**args)
    except (ValueError, RuntimeError, OSError, KeyError) as exc:
        parser.exit(1, f"Landsat processing failed: {exc}\n")
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
