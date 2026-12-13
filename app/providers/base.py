from abc import ABC, abstractmethod


class BaseProvider(ABC):

    @property
    @abstractmethod
    def name(self):
        pass

    @abstractmethod
    def models(self):
        pass

    @abstractmethod
    async def generate(self, model, prompt):
        pass

    def capabilities(self):
        return ["general"]

    def free_policy_allowed(self):
        return False
