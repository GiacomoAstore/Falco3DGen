import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Iterable, Tuple


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE_DIR = REPO_ROOT / "assets" / "animazioni_mixamo"


def normalize_slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return slug


def classify_clip(slug: str) -> dict:
    base_slug = re.sub(r"_\d+$", "", slug)
    loop_ids = {
        "idle", "walk", "walking", "run", "running", "fast_run",
        "sneak_walk", "dancing", "hip_hop_dancing",
    }
    one_shot_ids = {
        "jump", "jumping", "salute", "picking_up", "getting_up",
        "falling", "falling_to_landing",
    }
    if base_slug in loop_ids:
        clip_type = "loop"
    elif base_slug in one_shot_ids:
        clip_type = "one_shot"
    else:
        clip_type = "unknown"
    return {
        "id": slug,
        "name": slug.replace("_", " ").title(),
        "slug": slug,
        "kind": clip_type,
        "loop": clip_type == "loop",
    }


def scan_mixamo_directory(source_dir: Path) -> dict:
    source_dir = source_dir.resolve()
    source_dir.mkdir(parents=True, exist_ok=True)
    clips = []
    for path in sorted(source_dir.rglob("*"), key=lambda item: item.as_posix().lower()):
        if not path.is_file() or path.suffix.lower() != ".fbx":
            continue
        slug = normalize_slug(path.stem)
        entry = classify_clip(slug)
        entry.update({
            "file": path.name,
            "relative_path": path.relative_to(source_dir).as_posix(),
            "size_bytes": path.stat().st_size,
            "license": "Adobe Proprietary / User-Provided",
            "redistributable": False,
            "source": "Local user-provided Mixamo FBX",
        })
        clips.append(entry)

    slugs = [entry["slug"] for entry in clips]
    duplicates = sorted({slug for slug in slugs if slugs.count(slug) > 1})
    payload = {
        "schema_version": "1.0",
        "source": "assets/animazioni_mixamo",
        "redistributable": False,
        "clips": clips,
        "scan_summary": {
            "fbx_count": len(clips),
            "duplicate_slugs": duplicates,
            "unclassified_slugs": sorted(
                entry["slug"] for entry in clips if entry["kind"] == "unknown"
            ),
        },
    }
    return payload


def resolve_catalog_clip(source_dir: Path, relative_path: str) -> Tuple[dict, Path]:
    if not isinstance(relative_path, str) or not relative_path:
        raise ValueError("A catalog-relative Mixamo clip path is required.")

    root = source_dir.resolve()
    catalog = scan_mixamo_directory(root)
    entry = next(
        (clip for clip in catalog["clips"] if clip["relative_path"] == relative_path),
        None,
    )
    if entry is None:
        raise ValueError("The selected Mixamo clip is not in the local catalog.")

    candidate = (root / Path(*relative_path.split("/"))).resolve()
    if os.path.commonpath((str(root), str(candidate))) != str(root):
        raise ValueError("The selected Mixamo clip resolves outside the local clip directory.")
    if candidate.suffix.lower() != ".fbx" or not candidate.is_file():
        raise ValueError("The selected Mixamo clip is missing or is not an FBX file.")
    return entry, candidate


def write_catalog(source_dir: Path, output_path: Path) -> dict:
    payload = scan_mixamo_directory(source_dir)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return payload


def parse_args(argv: Iterable[str] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Scan local user-provided Mixamo FBX clips")
    parser.add_argument(
        "--source-dir",
        default=str(DEFAULT_SOURCE_DIR),
        help="Directory containing local Mixamo FBX files",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Catalog JSON path (default: <source-dir>/index.json)",
    )
    return parser.parse_args(list(argv) if argv is not None else sys.argv[1:])


def main() -> int:
    args = parse_args()
    source_dir = Path(args.source_dir).resolve()
    output_path = Path(args.output).resolve() if args.output else source_dir / "index.json"
    payload = write_catalog(source_dir, output_path)
    summary = payload["scan_summary"]
    print(
        "MIXAMO_CATALOG "
        f"fbx={summary['fbx_count']} "
        f"duplicates={len(summary['duplicate_slugs'])} "
        f"unclassified={len(summary['unclassified_slugs'])} "
        f"output={output_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
