"""Create the A3/A4 study manifests with frozen task IDs and prompt hashes."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from study_manifest import build_a3_manifest, build_a4_manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Create an A3/A4 study manifest")
    parser.add_argument("--variant", choices=("A3", "A4"), required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--sample-size", type=int, default=5, help="A4: tasks per dataset")
    parser.add_argument("--ds1000-size", type=int, default=18, help="A3: DS1000 subsample size")
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    if args.variant == "A3":
        manifest = build_a3_manifest(args.project_root, ds1000_sample_size=args.ds1000_size, seed=args.seed)
    else:
        manifest = build_a4_manifest(args.project_root, sample_size=args.sample_size, seed=args.seed)
    output = args.output or Path(f"ergebnisse/study-manifest-{args.variant}.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {output} (Variant {manifest['variant']}, seed {manifest['seed']})")
    entry: dict[str, Any]
    for name, entry in manifest["datasets"].items():
        frozen = entry.get("tasks") or entry.get("docs") or entry.get("scenario_ids") or []
        print(f"  {name}: {len(frozen)} frozen")
    if manifest.get("route_counts"):
        print(f"  route_counts: {manifest['route_counts']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
