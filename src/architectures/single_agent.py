from .common import session, public_task


class SingleAgent:
    def run(self, client, registry):
        if registry.workflow_contract == "planning_v1":
            if getattr(registry.runtime, "implementation_version", None) == "single_agent_v4":
                from .single_agent_v4 import run
            elif getattr(registry.runtime, "implementation_version", None) == "single_agent_v3":
                from .single_agent_v3 import run
            else:
                from .single_agent_v2 import run
            return run(client, registry)
        return session(client, registry, "single_agent", public_task(registry))
