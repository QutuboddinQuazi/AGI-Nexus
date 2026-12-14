class ModelRegistry:
    """In-memory registry for available AI providers and models."""

    def __init__(self):
        self._models = {}

    def register(self, provider, model, capabilities=None):
        if not provider or not model:
            raise ValueError("Provider and model are required")
        self._models[(provider, model)] = {
            "provider": provider,
            "model": model,
            "capabilities": sorted(set(capabilities or ["general"])),
        }

    def get(self, provider, model):
        item = self._models.get((provider, model))
        return dict(item) if item else None

    def list_models(self):
        return [dict(item) for item in self._models.values()]

    def find_by_capability(self, capability):
        return [
            dict(item)
            for item in self._models.values()
            if capability in item["capabilities"]
        ]

    def remove(self, provider, model):
        return self._models.pop((provider, model), None) is not None

    def remove_provider(self, provider):
        keys = [key for key in self._models if key[0] == provider]
        for key in keys:
            del self._models[key]
        return len(keys)

    def sync_provider(self, provider):
        name = provider.name
        current = set(provider.models())
        for key in list(self._models):
            if key[0] == name and key[1] not in current:
                del self._models[key]
        for model in current:
            self.register(name, model, provider.capabilities())
        return len(current)

    def sync_gateway(self, gateway):
        total = 0
        active = set(gateway.providers)
        for key in list(self._models):
            if key[0] not in active:
                del self._models[key]
        for provider in gateway.providers.values():
            total += self.sync_provider(provider)
        return total
