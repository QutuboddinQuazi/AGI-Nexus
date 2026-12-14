class LocalAIManager:
    """Connects the local provider, model registry and central gateway."""

    def __init__(self, gateway, registry):
        self.gateway = gateway
        self.registry = registry
        self.provider = None

    def attach(self, provider):
        if not provider.free_policy_allowed():
            raise PermissionError(
                "Local provider policy rejected registration"
            )
        self.gateway.register_provider(provider)
        self.provider = provider
        self.registry.sync_provider(provider)
        return {
            "provider": provider.name,
            "models": provider.models(),
            "registered": True,
        }

    async def discover(self):
        if self.provider is None:
            raise RuntimeError("No local provider attached")
        models = await self.provider.discover_models()
        self.registry.sync_provider(self.provider)
        return models

    def status(self):
        return {
            "connected": self.provider is not None,
            "provider": self.provider.name if self.provider else None,
            "models": self.provider.models() if self.provider else [],
            "health": (
                self.gateway.get_provider_health(self.provider.name)
                if self.provider else None
            ),
        }
