"""Permission tiers (Blueprint 7.4 / DECISIONS D-005).

0 free (read-only), 1 logged (own project), 2 explicit approval each time,
3 never. Unknown tools default to tier 2, so nothing new is ever free by accident.
"""

TIER_FREE, TIER_LOGGED, TIER_APPROVAL, TIER_NEVER = 0, 1, 2, 3

TOOL_TIERS = {
    "agi_system:system_status": TIER_FREE,
    "agi_system:project_summary": TIER_FREE,
    "agi_repository:list_files": TIER_FREE,
    "agi_repository:read_file": TIER_FREE,
    # Phase 4 Repository Intelligence: download public repos and analyse statically (D-016).
    "agi_repo_intel:analyze_repo": TIER_FREE,
    "agi_repo_intel:repo_card": TIER_FREE,
    "agi_repo_intel:search_repo": TIER_FREE,
    "agi_repo_intel:read_excerpt": TIER_FREE,
    "agi_repo_intel:list_repos": TIER_FREE,
}


class PermissionDenied(PermissionError):
    pass


def tier_of(server, tool):
    return TOOL_TIERS.get(f"{server}:{tool}", TIER_APPROVAL)


def authorize(server, tool, approvals=()):
    key = f"{server}:{tool}"
    tier = tier_of(server, tool)
    if tier >= TIER_NEVER:
        raise PermissionDenied(f"{key} is tier 3 (never allowed)")
    if tier == TIER_APPROVAL and key not in set(approvals or ()):
        raise PermissionDenied(f"{key} is tier 2: explicit approval required for this exact tool")
    return tier
