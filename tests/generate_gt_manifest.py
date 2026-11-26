import os
import json
import hashlib

FIXTURES_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "fixtures"))
MANIFEST_PATH = os.path.join(FIXTURES_DIR, "gt_manifest.json")

def hash_file(filepath: str) -> str:
    sha256 = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(8192):
            sha256.update(chunk)
    return sha256.hexdigest()

def generate_manifest():
    manifest = {
        "manifest_version": "1.0.0",
        "description": "Cryptographic SHA-256 manifest of immutable Ground Truth fixtures for Falco3DGen",
        "entries": {}
    }
    
    files = sorted(os.listdir(FIXTURES_DIR))
    for fname in files:
        if fname.endswith("_truth.json"):
            fpath = os.path.join(FIXTURES_DIR, fname)
            fhash = hash_file(fpath)
            with open(fpath, "r", encoding="utf-8") as f:
                content = json.load(f)
            
            category = content.get("category", "unknown")
            joints_count = len(content.get("joints", {})) if "joints" in content else 0
            
            entry = {
                "sha256": fhash,
                "category": category,
                "subcategory": content.get("subcategory", fname.replace("_truth.json", "")),
                "expected_pose_type": content.get("expected_pose_type", "unknown"),
                "joints_count": joints_count,
                "size_bytes": os.path.getsize(fpath)
            }
            for opt_key in (
                "expected_branch",
                "expected_template",
                "requires_skeleton_editor",
                "quality_gate_passed",
                "alternatives",
                "label_status",
            ):
                if opt_key in content:
                    entry[opt_key] = content[opt_key]
            manifest["entries"][fname] = entry
            print(f"Hashed {fname:35s}: {fhash[:16]}... ({joints_count} joints)")

    with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    print(f"\nManifest successfully written to {MANIFEST_PATH}")

if __name__ == "__main__":
    generate_manifest()

