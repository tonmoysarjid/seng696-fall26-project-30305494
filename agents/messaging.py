import asyncio
import json
from contextlib import contextmanager
from uuid import uuid4

from spade.agent import Agent
from spade.behaviour import CyclicBehaviour
from spade.message import Message
from spade.template import Template

ONTOLOGY = "timetabling.v1"


class MessageAgent(Agent):
    def __init__(self, jid, password, database):
        super().__init__(jid, password)
        self.database = database
        self.pending = {}
        self.current_action = None
        self.last_action = None
        self.action_count = 0

    @contextmanager
    def track_activity(self, action):
        previous = self.current_action
        self.current_action = action
        self.action_count += 1
        try:
            yield
        finally:
            self.last_action = action
            self.current_action = previous

    async def setup(self):
        self.requests = self.Requests()
        for behaviour, kind in ((self.requests, "request"), (self.Replies(), "reply")):
            template = Template()
            template.set_metadata("ontology", ONTOLOGY)
            template.set_metadata("kind", kind)
            self.add_behaviour(behaviour, template)

    async def request(self, peer, action, data, *, message_id=None, timeout=5):
        message_id = message_id or str(uuid4())
        future = asyncio.get_running_loop().create_future()
        self.pending[message_id] = (peer, future)
        message = self.packet(peer, "request", message_id, {"action": action, "data": data})
        try:
            await self.requests.send(message)
            return await asyncio.wait_for(future, timeout=timeout)
        finally:
            self.pending.pop(message_id, None)

    @staticmethod
    def packet(peer, kind, message_id, body):
        message = Message(to=peer, thread=message_id, body=json.dumps(body))
        message.set_metadata("ontology", ONTOLOGY)
        message.set_metadata("kind", kind)
        return message

    class Replies(CyclicBehaviour):
        async def run(self):
            message = await self.receive(timeout=1)
            if message is None or message.thread not in self.agent.pending:
                return
            peer, future = self.agent.pending[message.thread]
            if str(message.sender.bare) == peer and not future.done():
                try:
                    future.set_result(json.loads(message.body))
                except (TypeError, ValueError):
                    future.set_result({"error": "INVALID_RESPONSE"})

    class Requests(CyclicBehaviour):
        async def run(self):
            message = await self.receive(timeout=1)
            if message is None:
                return
            sender = str(message.sender.bare)
            try:
                envelope = json.loads(message.body)
                action = envelope["action"]
                if not isinstance(action, str):
                    raise ValueError("Invalid action")
                with self.agent.track_activity(action):
                    reply = await self.agent.handle(sender, message.thread, action, envelope["data"])
            except (KeyError, TypeError, ValueError):
                reply = {"error": "INVALID_REQUEST"}
            await self.send(self.agent.packet(sender, "reply", message.thread, reply))
