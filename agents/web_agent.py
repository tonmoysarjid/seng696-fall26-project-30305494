import asyncio

from spade.agent import Agent
from spade.behaviour import CyclicBehaviour


class WebAgent(Agent):
    class DummyBehaviour(CyclicBehaviour):
        async def run(self):
            await asyncio.sleep(5)

    async def setup(self):
        self.add_behaviour(self.DummyBehaviour())
