class AgentsController:
    def __init__(self, agents):
        self.agents = agents

    async def page(self, request):
        return {
            "agents": [
                {"name": agent.display_name, "jid": str(agent.jid), "running": agent.is_alive()}
                for agent in self.agents
            ]
        }
