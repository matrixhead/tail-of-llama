from aiohttp import web

from tail_of_the_llama.client import Client


class DummyClient(Client):
    NAME = "dummy-client"

    def is_the_client(self, request: web.Request) -> bool:
        return False

    async def rewrite_prompt(self, prompt: str) -> str:
        return prompt
