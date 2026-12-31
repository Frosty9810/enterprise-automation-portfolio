"""Exercise the runnable LangGraph and Strands paths through the real MCP transport."""

import json
import os
import socket
import unittest
from unittest.mock import AsyncMock, patch

import httpx2
from lab import (
    Case,
    ProcedureLookup,
    evaluate,
    fixture_transport,
    messages_adapter,
    procedure_session,
    read_fixture,
)
from pydantic import ValidationError


def block_ip_calls(method):
    def checked(sock, *args, **kwargs):
        if sock.family in {socket.AF_INET, socket.AF_INET6}:
            raise AssertionError("The offline lab attempted an IP connection")
        return method(sock, *args, **kwargs)

    return checked


class LangGraphAndStrandsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"STRANDS_OTEL_DISABLED": "true"}))
        self.enterContext(
            patch.object(socket.socket, "connect", block_ip_calls(socket.socket.connect))
        )
        self.enterContext(
            patch.object(socket.socket, "connect_ex", block_ip_calls(socket.socket.connect_ex))
        )
        self.enterContext(
            patch.object(socket, "getaddrinfo", side_effect=AssertionError("DNS in offline lab"))
        )

    async def test_both_runtimes_match_each_labeled_decision(self):
        cases = [Case.model_validate(row) for row in read_fixture("cases.json")]
        report = await evaluate(cases)
        self.assertEqual(report["provider"], "anthropic_messages_fixture")
        self.assertEqual(report["matches"], {"langgraph": 9, "strands": 9})
        self.assertEqual(len(report["cases"]), 2 * len(cases))
        for row in report["cases"]:
            with self.subTest(case=row["case"], runner=row["runner"]):
                self.assertEqual(row["decision"], row["expected"])
                if row["decision"]["status"] == "abstained":
                    self.assertIsNone(row["decision"]["citation"])

    async def test_mcp_surface_is_read_only_and_returns_the_exact_topic(self):
        async with procedure_session() as session:
            tools = (await session.list_tools()).tools
            self.assertEqual([tool.name for tool in tools], ["lookup_procedure"])
            self.assertTrue(tools[0].annotations.readOnlyHint)
            self.assertFalse(tools[0].annotations.destructiveHint)

            rejected = await session.call_tool("update_procedure", {"topic": "return-label"})
            self.assertTrue(rejected.isError)
            lookup = ProcedureLookup(session)
            evidence = await lookup.call("lookup_procedure", {"topic": "delivery-window"})
            self.assertEqual(
                [(row.procedure_id, row.revision, row.quote) for row in evidence.procedures],
                [
                    ("SYN-DEL", 1, "Schedule delivery within five business days."),
                    ("SYN-DEL", 2, "Schedule delivery within ten business days."),
                ],
            )
            absent = await lookup.call("lookup_procedure", {"topic": "customs-refund"})
            self.assertEqual(absent.procedures, [])

    async def test_policy_denies_unlisted_tools_and_bad_arguments_before_rpc(self):
        rpc = AsyncMock()
        lookup = ProcedureLookup(rpc)
        with self.assertRaises(PermissionError):
            await lookup.call("update_procedure", {"topic": "return-label"})
        for arguments in ({"topic": "../procedures"}, {"topic": "return-label", "write": True}, {}):
            with self.subTest(arguments=arguments), self.assertRaises(ValidationError):
                await lookup.call("lookup_procedure", arguments)
        rpc.call_tool.assert_not_awaited()

    async def test_messages_stub_receives_retrieved_evidence_and_uses_no_environment_auth(self):
        case = Case.model_validate(read_fixture("cases.json")[0])
        seen = []

        def transport(text):
            response = fixture_transport(text)

            async def capture(request):
                seen.append(request)
                return await response.handle_async_request(request)

            return httpx2.MockTransport(capture)

        async with procedure_session() as session:
            evidence = await ProcedureLookup(session).call(
                "lookup_procedure", {"topic": "return-label"}
            )
        with (
            patch("lab.fixture_transport", side_effect=transport),
            patch.dict(os.environ, {"ANTHROPIC_BASE_URL": "https://unexpected.invalid"}),
        ):
            async with messages_adapter(case) as adapter:
                response = await adapter.propose(case.question, evidence)
        self.assertEqual(json.loads(response), case.stub_response)
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].headers["authorization"], "Bearer fixture-key")
        request = json.loads(seen[0].content)
        self.assertEqual(request["model"], "fixture")
        self.assertEqual(
            json.loads(request["messages"][0]["content"]),
            {
                "question": case.question,
                "procedures": [
                    {
                        "topic": "return-label",
                        "procedure_id": "SYN-RET",
                        "revision": 3,
                        "quote": "Create a prepaid label for unopened kits within 30 calendar days.",
                    }
                ],
            },
        )


if __name__ == "__main__":
    unittest.main()
