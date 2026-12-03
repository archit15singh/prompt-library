"""Check an existing library locally and emit only aggregate counts."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys


def audit(groups):
    consolidated = any("family" in group for group in groups)
    sizes, families, templates, originals = Counter(), Counter(), Counter(), Counter()
    issues, origins = Counter(), Counter()
    reusable, supported, placeholders = 0, 0, 0
    for group in groups:
        prompts = group["prompts"]
        sizes[len(prompts)] += 1
        if not prompts:
            issues["empty_clusters"] += 1
        if consolidated and "family" not in group:
            issues["missing_family_metadata"] += 1
        family = group.get("family", "").strip().casefold()
        if family:
            families[family] += 1
        if family or not consolidated:
            reusable += 1
            template = group["template"]
            templates[" ".join(template.casefold().split())] += 1
            placeholders += "{{" in template and "}}" in template
        if consolidated:
            representatives = group.get("representative_ids", [])
            ids = {prompt["id"] for prompt in prompts}
            if (not 1 <= len(representatives) <= 3 or len(set(representatives)) != len(representatives)
                    or not set(representatives) <= ids):
                issues["invalid_representative_sets"] += 1
        sessions = set()
        for prompt in prompts:
            originals[prompt["text"]] += 1
            sources = prompt.get("sources", [])
            if not sources:
                issues["originals_without_provenance"] += 1
            for source in sources:
                origin = source.get("origin", "unknown")
                origins[origin] += 1
                if not source.get("file") or not source.get("record"):
                    issues["incomplete_source_references"] += 1
                if origin == "human" and (session := source.get("session_id") or source.get("file")):
                    sessions.add(session)
        if (family or not consolidated) and len(sessions) >= 2:
            supported += 1
    duplicate_originals = sum(count - 1 for count in originals.values())
    if duplicate_originals:
        issues["duplicate_original_assignments"] = duplicate_originals
    return {
        "consolidated": consolidated, "clusters": len(groups), "unique_originals": len(originals),
        "families": len(families) if consolidated else None,
        "browse_only_clusters": len(groups) - reusable if consolidated else None,
        "cluster_size_histogram": dict(sorted(sizes.items())),
        "reusable_templates": reusable, "templates_with_placeholders": placeholders,
        "reusable_clusters_supported_by_multiple_human_sessions": supported,
        "repeated_exact_templates": sum(count - 1 for count in templates.values()),
        "occurrences_by_origin": dict(origins), "issues": dict(issues),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", required=True, type=Path)
    parser.add_argument("--check", action="store_true", help="exit 1 for integrity issues")
    args = parser.parse_args()
    result = audit(json.loads(args.library.expanduser().read_text(encoding="utf-8"))["groups"])
    print(json.dumps(result, indent=2))
    return int(args.check and bool(result["issues"]))


if __name__ == "__main__":
    sys.exit(main())
