from app.providers.base import BaseProvider
from app.core.provider_health import ProviderHealthMonitor


class ModelGateway:
    def __init__(self):
        self.providers = {}
        self.health_monitor = ProviderHealthMonitor()

    def register_provider(self, provider: BaseProvider):
        if not provider.free_policy_allowed():
            raise PermissionError(
                f"Provider blocked by AGI Nexus Free-Only policy: {provider.name}"
            )
        self.providers[provider.name] = provider
        self.health_monitor.register(provider.name)

    def list_providers(self):
        return list(self.providers.keys())

    def list_models(self):
        return {
            name: provider.models()
            for name, provider in self.providers.items()
        }

    def get_provider_health(self, provider_name):
        return self.health_monitor.get_status(provider_name)

    def get_all_provider_health(self):
        return self.health_monitor.get_all_status()

    async def generate(self, provider_name, model, prompt):
        provider = self.providers.get(provider_name)
        if provider is None:
            raise ValueError(f"Provider not found: {provider_name}")
        if model not in provider.models():
            raise ValueError(f"Model not available: {model}")

        try:
            result = await provider.generate(model, prompt)
            self.health_monitor.record_success(provider_name)
            return result
        except Exception as error:
            self.health_monitor.record_failure(provider_name, error)
            raise

    async def probe_provider(
        self,
        provider_name,
        prompt="AGI Nexus provider recovery probe",
    ):
        provider = self.providers.get(provider_name)
        if provider is None:
            return {
                "success": False,
                "message": f"Provider not found: {provider_name}",
            }

        models = provider.models()
        if not models:
            return {"success": False, "message": "No models available"}

        try:
            result = await provider.generate(models[0], prompt)
            self.health_monitor.record_success(provider_name)
            return {
                "success": True,
                "provider": provider_name,
                "message": "Provider recovery probe successful",
                "response": result,
            }
        except Exception as error:
            self.health_monitor.record_failure(provider_name, error)
            return {
                "success": False,
                "provider": provider_name,
                "message": "Provider recovery probe failed",
                "error": str(error),
            }

    async def generate_with_fallback(
        self,
        prompt,
        preferred_provider=None,
        required_capability=None,
        preferred_model=None,
    ):
        errors = []
        eligible = []

        for name, provider in self.providers.items():
            models = provider.models()
            if required_capability is not None:
                if required_capability not in provider.capabilities():
                    continue
            if preferred_model and preferred_model not in models:
                continue
            if not models:
                continue
            health = self.get_provider_health(name)
            if health["status"] == "unavailable":
                continue
            eligible.append(name)

        if preferred_provider in eligible:
            eligible.remove(preferred_provider)
            eligible.insert(0, preferred_provider)

        for name in eligible:
            provider = self.providers[name]
            models = provider.models()
            model = (
                preferred_model
                if preferred_model and preferred_model in models
                else models[0]
            )
            try:
                result = await self.generate(name, model, prompt)
                return {
                    "success": True,
                    "provider": name,
                    "model": model,
                    "response": result,
                    "fallback_used": (
                        name != preferred_provider
                        if preferred_provider else False
                    ),
                }
            except Exception as error:
                errors.append({
                    "provider": name,
                    "error": str(error),
                })

        return {
            "success": False,
            "message": (
                "No compatible healthy providers available"
                if not eligible else "All compatible providers failed"
            ),
            "required_capability": required_capability,
            "errors": errors,
        }

    async def generate_for_task(
        self,
        task_type,
        prompt,
        router,
        preferred_provider=None,
        preferred_model=None,
    ):
        decision = router.route(
            task_type,
            self,
            preferred_provider=preferred_provider,
            preferred_model=preferred_model,
        )

        if decision["provider"] is None:
            return {
                "success": False,
                "task": task_type,
                "message": "No suitable provider available",
                "routing": decision,
            }

        result = await self.generate_with_fallback(
            prompt,
            preferred_provider=decision["provider"],
            required_capability=task_type,
            preferred_model=preferred_model,
        )
        return {
            "success": bool(result.get("success")),
            "task": task_type,
            "routing": decision,
            "result": result,
        }
