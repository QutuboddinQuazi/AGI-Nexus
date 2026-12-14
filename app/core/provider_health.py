class ProviderHealthMonitor:
    def __init__(self, failure_threshold=3):
        self.health = {}
        self.failure_threshold = max(1, int(failure_threshold))

    def register(self, provider_name):
        if provider_name not in self.health:
            self.health[provider_name] = {
                "status": "unknown",
                "total_successes": 0,
                "total_failures": 0,
                "consecutive_failures": 0,
                "last_error": None,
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
        data["status"] = (
            "unavailable"
            if data["consecutive_failures"] >= self.failure_threshold
            else "degraded"
        )

    def get_status(self, provider_name):
        self.register(provider_name)
        return self.health[provider_name].copy()

    def get_all_status(self):
        return {
            name: data.copy()
            for name, data in self.health.items()
        }
