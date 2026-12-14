class ModelRouter:
    """Selects a healthy provider/model for a requested capability."""

    def route(
        self,
        task_type,
        gateway,
        preferred_provider=None,
        preferred_model=None,
    ):
        candidates = []

        for provider_name, provider in gateway.providers.items():
            models = provider.models()
            capabilities = provider.capabilities()

            if task_type not in capabilities or not models:
                continue
            if preferred_provider and provider_name != preferred_provider:
                continue
            if preferred_model and preferred_model not in models:
                continue

            health = gateway.get_provider_health(provider_name)
            if health.get("status") == "unavailable":
                continue

            candidates.append({
                "task": task_type,
                "provider": provider_name,
                "model": preferred_model or models[0],
                "matched_capability": task_type,
                "health": health.get("status", "unknown"),
            })

        if preferred_provider:
            candidates.sort(
                key=lambda item: item["provider"] != preferred_provider
            )

        if candidates:
            return candidates[0]

        return {
            "task": task_type,
            "provider": None,
            "model": None,
            "matched_capability": None,
            "error": "No suitable healthy provider/model available",
        }
