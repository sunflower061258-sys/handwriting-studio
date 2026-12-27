"""End-to-end MCP stdio handshake test."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
except ImportError as exc:  # optional MCP server dependency
    raise unittest.SkipTest(f"optional mcp package unavailable: {exc}") from exc

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SERVER = os.path.join(PROJECT_ROOT, "mcp_server.py")


class TestMcpTransport(unittest.IsolatedAsyncioTestCase):
    async def test_list_tools_and_render(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hs-mcp-e2e-") as tmp:
            params = StdioServerParameters(
                command=sys.executable,
                args=[SERVER],
                cwd=PROJECT_ROOT,
                env={
                    **os.environ,
                    "HS_DATA_DIR": tmp,
                    "HS_MCP_LOG_LEVEL": "ERROR",
                },
            )
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools = await session.list_tools()
                    names = {tool.name for tool in tools.tools}
                    self.assertEqual(
                        names,
                        {
                            "get_status",
                            "analyze",
                            "render",
                            "get_page_image",
                            "list_outputs",
                            "list_glyphs",
                            "generate_patch_sheet",
                            "import_glyph_sheet",
                        },
                    )

                    rendered = await session.call_tool(
                        "render", {"text": "Hello MCP\n\n# Q1\nTest $x^2$"}
                    )
                    payload = json.loads(rendered.content[0].text)
                    self.assertTrue(payload["ok"], payload)
                    self.assertGreaterEqual(payload["page_count"], 1)

                    image = await session.call_tool(
                        "get_page_image", {"pdf_path": payload["pdf_path"], "dpi": 72}
                    )
                    self.assertEqual(image.content[0].type, "image")


if __name__ == "__main__":
    unittest.main()
