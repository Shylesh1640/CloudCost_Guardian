"""Flag allowlist reference for Phase 5 optimization agent.

Contains the 16 Phase-2 allowlisted Flagsmith flags.  The optimization agent
and risk agent reference this list to ensure every suggested flag is valid.

Do not modify this file — new flags must be added through the Phase 2
allowlist process, not through the agent system.
"""

#: The 16 Phase-2 allowlisted Flagsmith flags
FLAG_ALLOWLIST: frozenset[str] = frozenset(
    {
        "recommendation_engine_enabled",
        "image_processing_enabled",
        "background_jobs_enabled",
        "analytics_engine_enabled",
        "notifications_enabled",
        "lightweight_processing_enabled",
        "caching_enabled",
        "high_frequency_polling_enabled",
        "recommendation_heavy_mode",
        "image_batch_size",
        "job_processing_interval",
        "max_concurrent_jobs",
        "analytics_complexity",
        "analytics_sampling_rate",
        "notification_batching_enabled",
        "notification_channels",
    }
)


def is_allowlisted(flag: str) -> bool:
    """Return True if *flag* is in the Phase-2 allowlist."""
    return flag in FLAG_ALLOWLIST


def validate_flag_name(flag_name: str) -> None:
    """Raise ValueError if *flag_name* is not in the allowlist."""
    if not is_allowlisted(flag_name):
        raise ValueError(
            f"Flag '{flag_name}' is not in the Phase-2 allowlist"
        )