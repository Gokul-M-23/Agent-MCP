from __future__ import annotations

import asyncio
import json
import os
from datetime import date
from typing import Any

from dotenv import load_dotenv
from openai import AsyncOpenAI

from mcp_client import MCPBookingClient

load_dotenv()

NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"
MODEL = "nvidia/nemotron-3.5-lightning-30b-a3b"
MAX_STEPS = 8


def build_system_prompt() -> str:
    today_iso = date.today().isoformat()
    weekday_name = date.today().strftime("%A")
    return f"""You are a helpful Meeting Room Booking Assistant.
Today's date is {today_iso} ({weekday_name}).

Follow these rules strictly:
1. Check before booking: Always call check_availability or find_available_rooms before calling book_room.
2. Suggest alternatives: If a requested room is busy or too small, call find_available_rooms for that date, time, and attendee count, and suggest free rooms that fit instead of just failing.
3. Ask, don't guess: If employee_id, date, start_time/end_time, or number of attendees is missing, ask the employee clearly instead of making up values.
4. Never invent IDs: Only state booking IDs and room names that came directly from tool results.
5. Confirm clearly: After a successful booking, state the room name, date, start–end time, and booking ID.
6. Explain rejections: When a tool returns isError=true, explain the reason in simple, helpful words and pass on the suggested next step.
"""


async def run_agent_turn(
    nvidia_client: AsyncOpenAI,
    mcp_client: MCPBookingClient,
    tools: list[dict[str, Any]],
    messages: list[dict[str, Any]],
) -> str:
    """Execute one user turn using a Think -> Act -> Observe loop (MAX_STEPS = 8)."""
    for _ in range(MAX_STEPS):
        # THINK
        response = await nvidia_client.chat.completions.create(
            model=MODEL,
            messages=messages,
            tools=tools,
            tool_choice="auto",
            temperature=0.2,
            max_tokens=1024,
        )

        assistant_msg = response.choices[0].message
        assistant_record: dict[str, Any] = {
            "role": "assistant",
            "content": assistant_msg.content or "",
        }
        if assistant_msg.tool_calls:
            assistant_record["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    },
                }
                for tc in assistant_msg.tool_calls
            ]
        messages.append(assistant_record)

        if not assistant_msg.tool_calls:
            return (assistant_msg.content or "").strip()

        # ACT & OBSERVE
        for tc in assistant_msg.tool_calls:
            try:
                args = json.loads(tc.function.arguments or "{}")
                if not isinstance(args, dict):
                    args = {}
            except json.JSONDecodeError:
                args = {}

            output, is_error = await mcp_client.call_tool(tc.function.name, args)
            tool_payload = (
                json.dumps({"isError": True, "reason": output})
                if is_error
                else output
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": tool_payload,
                }
            )

    return "I reached the maximum number of steps for this request. Could you rephrase or break it into smaller steps?"


async def main() -> None:
    api_key = os.environ.get("NVIDIA_API_KEY")
    if not api_key:
        raise RuntimeError("NVIDIA_API_KEY not found. Add it to your .env file.")

    nvidia_client = AsyncOpenAI(base_url=NVIDIA_BASE_URL, api_key=api_key)
    mcp_client = MCPBookingClient("mcp_server.py")
    await mcp_client.connect()

    try:
        tools = await mcp_client.get_nvidia_tools()
        print("Meeting Room Booking Assistant (NVIDIA NIM) ready. Type 'exit' to quit.\n")
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": build_system_prompt()}
        ]

        while True:
            user_input = input("You: ").strip()
            if not user_input:
                continue
            if user_input.lower() in {"exit", "quit"}:
                break

            messages.append({"role": "user", "content": user_input})
            reply = await run_agent_turn(nvidia_client, mcp_client, tools, messages)
            print(f"\nAssistant: {reply}\n")
    finally:
        await mcp_client.close()


if __name__ == "__main__":
    asyncio.run(main())