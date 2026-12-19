import asyncio
from collections.abc import Awaitable, Callable
from math import isfinite
from typing import Any, TypedDict

from google import genai
from google.genai import errors, types
from httpx import HTTPError
from langgraph.graph import END, START, StateGraph

from .models import InstructionDraft


class InstructionUnavailable(Exception):
    pass


class ParseState(TypedDict, total=False):
    text: str
    draft: InstructionDraft


Extractor = Callable[[str, str], Awaitable[InstructionDraft]]


def gemini_extractor(api_key: str, model: str) -> Extractor:
    async def extract(text: str, system_instruction: str) -> InstructionDraft:
        try:
            async with asyncio.timeout(15):
                async with genai.Client(api_key=api_key).aio as client:
                    response = await client.models.generate_content(
                        model=model,
                        contents=text,
                        config=types.GenerateContentConfig(
                            system_instruction=system_instruction,
                            response_mime_type="application/json",
                            response_json_schema=InstructionDraft.model_json_schema(),
                        ),
                    )
                    return InstructionDraft.model_validate_json(response.text or "")
        except (errors.APIError, HTTPError, TimeoutError, ValueError) as error:
            raise InstructionUnavailable("Gemini couldn't prepare this draft. Use the manual form or try again.") from error

    return extract


class InstructionParser:
    def __init__(self, warehouse_map: dict[str, Any], extract: Extractor | None):
        self.extract = extract
        self.location_ids = {location["id"] for location in warehouse_map["locations"]}
        self.lane_ids = {lane["id"] for lane in warehouse_map["lanes"]}
        locations = "\n".join(f"{location['id']}: {location['name']}" for location in warehouse_map["locations"])
        lanes = "\n".join(f"{lane_id}: {lane_id.removeprefix('LANE_').replace('_', ' ').lower()} lane"
                          for lane_id in sorted(self.lane_ids))
        self.prompt = f"""Extract one warehouse delivery using the schema. Return a draft only.
Use the exact pickup, destination, and restricted lane IDs listed below. Match unambiguous aliases such as
“Receiving” to DOCK_IN and “Storage B” to STORAGE_B. Convert explicit weights to kg and relative deadlines to
minutes. Use null for missing or ambiguous values and add a short issue for any uncertainty, unsupported
absolute deadline, or unrecognized requested restriction. Default priority to normal. Never invent a load,
location, capacity, deadline, or restriction. If the text describes multiple deliveries, request one at a time.

Locations:
{locations}

Lanes:
{lanes}
"""
        graph = StateGraph(ParseState)
        graph.add_node("understand_instruction", self.understand_instruction)
        graph.add_node("validate_constraints", self.validate_constraints)
        graph.add_edge(START, "understand_instruction")
        graph.add_edge("understand_instruction", "validate_constraints")
        graph.add_edge("validate_constraints", END)
        self.workflow = graph.compile()

    @property
    def available(self) -> bool:
        return self.extract is not None

    async def parse(self, text: str) -> InstructionDraft:
        state = await self.workflow.ainvoke({"text": text})
        return state["draft"]

    async def understand_instruction(self, state: ParseState) -> ParseState:
        if self.extract is None:
            raise InstructionUnavailable("Gemini is offline. Use the manual form or try the example.")
        return {"draft": await self.extract(state["text"], self.prompt)}

    def validate_constraints(self, state: ParseState) -> ParseState:
        draft = state["draft"].model_copy(deep=True)
        if draft.pickup_id not in self.location_ids:
            draft.pickup_id = None
            draft.issues.append("Choose a pickup location.")
        if draft.dropoff_id not in self.location_ids or draft.dropoff_id == draft.pickup_id:
            draft.dropoff_id = None
            draft.issues.append("Choose a destination different from the pickup.")
        if draft.weight_kg is None or not isfinite(draft.weight_kg) or draft.weight_kg <= 0:
            draft.weight_kg = None
            draft.issues.append("Enter the load weight in kilograms.")
        if draft.min_capacity_kg is not None and (not isfinite(draft.min_capacity_kg) or draft.min_capacity_kg <= 0):
            draft.min_capacity_kg = None
            draft.issues.append("Review the minimum forklift capacity.")
        if draft.deadline_minutes is not None and (not isfinite(draft.deadline_minutes) or draft.deadline_minutes <= 0):
            draft.deadline_minutes = None
            draft.issues.append("Review the delivery deadline.")
        if any(lane not in self.lane_ids for lane in draft.avoid_lane_ids):
            draft.issues.append("Review the lanes to avoid. One or more lane names were not recognized.")
        draft.avoid_lane_ids = list(dict.fromkeys(lane for lane in draft.avoid_lane_ids if lane in self.lane_ids))
        draft.issues = list(dict.fromkeys(draft.issues))
        return {"draft": draft}
