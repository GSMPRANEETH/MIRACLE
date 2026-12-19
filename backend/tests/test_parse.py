import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from app.config import Settings
from app.nemo_agents import parse_agent
from app.nemo_agents.parse_agent import parse_offline, parse_request
from app.schemas import DomainError
from app.seed import DEMOS


# The 10 seed sentences from seed.py and the draft each must produce (arch.md §12).
EXPECTED = [
    dict(weight_kg=800, pickup="A3", dropoff="Dock 2", priority="urgent", avoid_zones=["corridor C"]),
    dict(weight_kg=450, pickup="Dock 1", dropoff="A2", priority="high"),
    dict(weight_kg=1200, pickup="Truck 1", dropoff="A1"),
    dict(weight_kg=600, pickup="A1", dropoff="P1", deadline_min=2),
    dict(weight_kg=250, pickup="B1", dropoff="Dock 2"),
    dict(weight_kg=1100, pickup="A2", dropoff="Dock 1", priority="urgent"),
    dict(weight_kg=350, pickup="Dock 1", dropoff="A3", avoid_zones=["corridor A"]),
    dict(weight_kg=900, pickup="P1", dropoff="B1", priority="high"),
    dict(weight_kg=1600, pickup="A3", dropoff="Truck 1", deadline_min=3),
    dict(weight_kg=180, pickup="A2", dropoff="Dock 2"),
]


def gemini_client(text: str | None = None, error: Exception | None = None) -> MagicMock:
    generate = AsyncMock(side_effect=error) if error else AsyncMock(return_value=SimpleNamespace(text=text))
    session = MagicMock()
    session.models.generate_content = generate
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=session)
    context.__aexit__ = AsyncMock(return_value=False)
    client = MagicMock()
    client.return_value.aio = context
    return client


class RegexFallbackTest(unittest.TestCase):
    def test_all_ten_seed_sentences_parse_to_the_expected_task(self):
        self.assertEqual(len(DEMOS), 10)
        for sentence, expected in zip(DEMOS, EXPECTED, strict=True):
            with self.subTest(sentence=sentence):
                draft = parse_offline(sentence).model_dump()
                expected = {"priority": "normal", "deadline_min": None, "min_capacity_kg": None,
                            "avoid_zones": [], **expected}
                self.assertEqual(draft, expected)

    def test_incomplete_and_malformed_requests_ask_for_clarification(self):
        for text in ("Move the pallet to Dock 2", "Move 300 kg somewhere", "Move 300 kg from A1 to A2 within soon"):
            with self.subTest(text=text), self.assertRaises(DomainError):
                parse_offline(text)


class GeminiParseTest(unittest.TestCase):
    def test_demo_mode_never_calls_gemini(self):
        settings = Settings(demo_mode=True, gemini_api_key="key")
        with patch.object(parse_agent.genai, "Client") as client:
            draft, warnings = asyncio.run(parse_request(DEMOS[0], "", settings))
        client.assert_not_called()
        self.assertEqual((draft.weight_kg, warnings), (800, []))

    def test_gemini_structured_output_is_used_at_temperature_zero(self):
        reply = ('{"weight_kg": 800, "pickup": "A3", "dropoff": "DOCK2", "priority": "urgent", '
                 '"deadline_min": null, "min_capacity_kg": null, "avoid_zones": ["CORRIDOR_C"]}')
        client = gemini_client(reply)
        with patch.object(parse_agent.genai, "Client", client):
            draft, warnings = asyncio.run(parse_request(DEMOS[0], "A3 = A3", Settings(gemini_api_key="key")))
        self.assertEqual((draft.dropoff, draft.avoid_zones, warnings), ("DOCK2", ["CORRIDOR_C"], []))
        config = client.return_value.aio.__aenter__.return_value.models.generate_content.call_args.kwargs["config"]
        self.assertEqual(config.temperature, 0)
        self.assertEqual(config.response_mime_type, "application/json")

    def test_gemini_failure_falls_back_to_the_regex_parser(self):
        with patch.object(parse_agent.genai, "Client", gemini_client(error=TimeoutError())):
            draft, warnings = asyncio.run(parse_request(DEMOS[1], "", Settings(gemini_api_key="key")))
        self.assertEqual((draft.weight_kg, draft.priority), (450, "high"))
        self.assertIn("offline parser", warnings[0])

    def test_missing_key_uses_the_regex_parser_with_a_warning(self):
        draft, warnings = asyncio.run(parse_request(DEMOS[2], "", Settings(gemini_api_key="")))
        self.assertEqual(draft.weight_kg, 1200)
        self.assertIn("unconfigured", warnings[0])


if __name__ == "__main__":
    unittest.main()
