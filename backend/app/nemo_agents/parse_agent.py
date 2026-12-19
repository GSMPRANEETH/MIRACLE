import asyncio
import re

from google import genai
from google.genai import errors, types
from httpx import HTTPError
from pydantic import ValidationError

from nat.builder.builder import Builder
from nat.builder.function_info import FunctionInfo
from nat.cli.register_workflow import register_function
from nat.data_models.function import FunctionBaseConfig

from ..config import Settings
from ..schemas import DomainError, TaskDraft
from .state import ENGINE, PipelineState


WEIGHT = re.compile(r"\b([\d,]+)\s*(?:kg|kilograms?)\b", re.I)
STOPS = re.compile(
    r"\bfrom\s+(.+?)\s+to\s+(.+?)(?=[,;.!]|\s+(?:urgent|high|normal|within|avoid|with)\b|$)", re.I
)
DEADLINE = re.compile(r"\bwithin\s+(\d+)\s*(?:min(?:ute)?s?)\b", re.I)
CAPACITY = re.compile(r"\b(?:minimum\s+capacity|at\s+least)\s*(?:of\s+)?([\d,]+)\s*kg\b", re.I)
AVOID = re.compile(r"\bavoid\s+(.+?)(?=[;.!]|\s+(?:urgent|high\s+priority|within|with)\b|$)", re.I)


def parse_offline(text: str) -> TaskDraft:
    weight, stops = WEIGHT.search(text), STOPS.search(text)
    if not weight or not stops:
        raise DomainError('Enter one delivery with a weight in kg, a pickup, and a destination. '
                          'Example: Move 800 kg from A3 to Dock 2, urgent.')
    deadline, capacity, avoid = DEADLINE.search(text), CAPACITY.search(text), AVOID.search(text)
    if re.search(r"\bwithin\b", text, re.I) and not deadline:
        raise DomainError("Use a whole number of minutes for the deadline.")
    priority = "urgent" if re.search(r"\burgent\b", text, re.I) else (
        "high" if re.search(r"\bhigh(?:\s+priority)?\b", text, re.I) else "normal"
    )
    restrictions = re.split(r"\s*(?:,|\band\b)\s*", avoid[1], flags=re.I) if avoid else []
    try:
        return TaskDraft(weight_kg=int(weight[1].replace(",", "")), pickup=stops[1], dropoff=stops[2],
                         priority=priority, deadline_min=int(deadline[1]) if deadline else None,
                         min_capacity_kg=int(capacity[1].replace(",", "")) if capacity else None,
                         avoid_zones=restrictions)
    except (ValidationError, ValueError) as error:
        raise DomainError("Check the load weight, minimum capacity, and deadline.") from error


async def parse_request(text: str, zones: str, settings: Settings) -> tuple[TaskDraft, list[str]]:
    if settings.demo_mode:
        return parse_offline(text), []
    if not settings.gemini_api_key:
        return parse_offline(text), ["Gemini is unconfigured. The offline parser processed this request."]

    prompt = f"""Extract exactly one warehouse delivery in the supplied JSON schema.
Copy allowed zone codes for the pickup and destination. Convert units to whole kg and minutes only
if exact. Use null for omitted optional constraints and include every avoidance restriction the operator
specifies. Use urgent only when the operator requests urgency. If the request is incomplete, ambiguous,
or not a single delivery, return an empty pickup and destination so validation can request clarification.

Known zones and corridors:
{zones}
"""
    try:
        async with asyncio.timeout(12):
            async with genai.Client(api_key=settings.gemini_api_key).aio as client:
                response = await client.models.generate_content(
                    model=settings.gemini_model, contents=text,
                    config=types.GenerateContentConfig(system_instruction=prompt, temperature=0,
                                                       response_mime_type="application/json",
                                                       response_json_schema=TaskDraft.model_json_schema()),
                )
        return TaskDraft.model_validate_json(response.text or ""), []
    except (errors.APIError, HTTPError, TimeoutError, ValueError):
        return parse_offline(text), ["Gemini was unavailable. The offline parser processed this request."]


class ParseConfig(FunctionBaseConfig, name="miracle_parse"):
    pass


@register_function(config_type=ParseConfig)
async def parse_agent(_: ParseConfig, _builder: Builder):
    """Parse Agent: Gemini structured output (LLMTool) with the regex fallback for offline demos."""
    async def run(state: PipelineState) -> PipelineState:
        engine = ENGINE.get()
        catalog = await asyncio.to_thread(engine.catalog)
        names = "\n".join(f"{alias} = {code}" for alias, code in sorted(catalog.items()))
        draft, warnings = await parse_request(state.text, names, engine.settings)
        return state.model_copy(update={"draft": draft, "warnings": warnings})

    yield FunctionInfo.from_fn(run)
