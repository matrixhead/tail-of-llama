from aiohttp import web

from llama_prefix_cache.client import Client


class OpenCodeClient(Client):
    NAME = "open-code"

    def is_the_client(self, request: web.Request) -> bool:
        return "x-opencode-client" in request.headers

    async def rewrite_prompt(self, prompt: str) -> str:
        # This extension does nothing nowadays because OpenCode prompts became cache-friendly in newer versions.
        return prompt
