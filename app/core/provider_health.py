class ProviderHealthMonitor:

    def __init__(self):
        self.health = {}

    def register(self, provider_name):
        if provider_name not in self.health:
            self.health[provider_name] = {
                "status": "unknown",
                "total_successes": 0,
                "total_failures": 0,
                "consecutive_failures": 0,
                "last_error": None
            }

    def record_success(self, provider_name):
        self.register(provider_name)

        data = self.health[provider_name]

        data["total_successes"] += 1
        data["consecutive_failures"] = 0
        data["status"] = "healthy"
        data["last_error"] = None

    def record_failure(self, provider_name, error):
        self.register(provider_name)

        data = self.health[provider_name]

        data["total_failures"] += 1
        data["consecutive_failures"] += 1
        data["last_error"] = str(error)

        if data["consecutive_failures"] >= 3:
            data["status"] = "unavailable"
        else:
            data["status"] = "degraded"

    def get_status(self, provider_name):
        self.register(provider_name)
        return self.health[provider_name].copy()

    def get_all_status(self):
        return {
            name: data.copy()
            for name, data in self.health.items()
        }
