"""Chat requests must never prompt the server operator to sign in."""

import json
import unittest
from unittest.mock import patch

from server import api
from server.schemas import ChatCompletionRequest


class ServerAuthenticationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # Keep the real server client, but stop before any session or network I/O.
        auth = patch(
            "copilot.client.load_auth", side_effect=RuntimeError("Run python -m copilot login")
        )
        self.load_auth = auth.start()
        self.addCleanup(auth.stop)
        limiter = patch.object(api, "_rate_limited_response", return_value=None)
        limiter.start()
        self.addCleanup(limiter.stop)

    def test_missing_session_returns_a_noninteractive_error(self):
        request = ChatCompletionRequest(messages=[{"role": "user", "content": "Hello"}])
        response = api.chat_completions(request)

        self.load_auth.assert_called_once()
        self.assertIs(self.load_auth.call_args.kwargs["auto_login"], False)
        self.assertEqual(response.status_code, 502)
        error = json.loads(response.body)["error"]
        self.assertEqual(error["type"], "upstream_error")
        self.assertIn("python -m copilot login", error["message"])

    async def test_missing_session_ends_stream_without_interactive_login(self):
        request = ChatCompletionRequest(
            messages=[{"role": "user", "content": "Hello"}], stream=True
        )
        response = api.chat_completions(request)
        events = [event async for event in response.body_iterator]

        self.load_auth.assert_called_once()
        self.assertIs(self.load_auth.call_args.kwargs["auto_login"], False)
        self.assertEqual(events[-1], "data: [DONE]\n\n")
        choice = json.loads(events[-2].removeprefix("data: "))["choices"][0]
        self.assertEqual(choice["finish_reason"], "error")
        self.assertIn("python -m copilot login", choice["delta"]["content"])
