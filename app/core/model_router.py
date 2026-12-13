class ModelRouter:

    def route(self, task_type, gateway):

        for provider_name, provider in gateway.providers.items():

            capabilities = provider.capabilities()
            models = provider.models()

            if task_type in capabilities and models:
                return {
                    "task": task_type,
                    "provider": provider_name,
                    "model": models[0],
                    "matched_capability": task_type
                }

        return {
            "task": task_type,
            "provider": None,
            "model": None,
            "matched_capability": None,
            "error": "No suitable provider available"
        }
