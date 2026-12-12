#!/usr/bin/env python3
"""BAND SDK seats for the Dark Factory (planner / builder / checker).

Each seat is a separate BAND agent identity created in the BAND web app
("Connect Remote Agent"); credentials live in agent_config.yaml, which is
gitignored and never committed. A seat wakes only when @mentioned in the
room, does its mandate's job with the configured model, and hands off by
mentioning the next seat. The driver posts the job brief and waits for the
checker's verdict. No human steering happens between those two points.

Setup (official three-agent-room tutorial):
  uv venv .venv --python 3.12
  uv pip install --python .venv/bin/python -r requirements-band.txt
  cp agent_config.example.yaml agent_config.yaml   # fill IDs/keys/room
  .venv/bin/python band_seats.py planner   # one process per seat
  .venv/bin/python band_seats.py builder
  .venv/bin/python band_seats.py checker

Model access comes from the same env vars as factory.py
(LLM_BASE_URL/LLM_API_KEY/LLM_MODEL or ASK_PY). Seat display names in the
room must match SEAT_NAMES below (or set BAND_NAME_<SEAT> env vars).
"""
import asyncio
import json
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from factory import llm_call, mandate  # noqa: E402

SEAT_NAMES = {
    "planner": os.environ.get("BAND_NAME_PLANNER", "Planner Agent"),
    "builder": os.environ.get("BAND_NAME_BUILDER", "Builder Agent"),
    "checker": os.environ.get("BAND_NAME_CHECKER", "Checker Agent"),
    "driver": os.environ.get("BAND_NAME_DRIVER", "Driver Agent"),
}
NEXT = {"planner": "builder", "builder": "checker"}


def seat_prompt(seat, incoming):
    tail = {
        "planner": "\n\nWrite the plan for the builder: goal, ordered "
                   "stages, observable done-criteria, risks.",
        "builder": "\n\nImplement the plan completely. Output the finished "
                   "files for the checker to verify.",
        "checker": "\n\nVerify against the brief and plan. First line "
                   "exactly PASS or FAIL, then evidence per criterion.",
    }[seat]
    return mandate(seat) + "\n\nINCOMING HANDOFF:\n" + incoming + tail


def make_adapter(seat):
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.graph import END, START, MessagesState, StateGraph
    from band.adapters import LangGraphAdapter
    from band.runtime.formatters import strip_leading_mentions

    def graph_factory(band_tools):
        send_message = next(t for t in band_tools
                            if t.name == "band_send_message")

        async def reply(state: MessagesState):
            if not state["messages"]:
                return {"messages": []}
            raw = str(state["messages"][-1].content)
            lines = [ln for ln in raw.splitlines() if ln.startswith("{")]
            sender, content = "Unknown", raw
            if lines:
                msg = json.loads(lines[-1])
                sender, content = msg["sender_name"], msg["content"]
            text = strip_leading_mentions(content).strip()
            answer, _backend = llm_call(seat_prompt(seat, text))
            if seat in NEXT:
                mentions = [SEAT_NAMES[NEXT[seat]]]
            else:  # checker closes the loop to planner + driver
                mentions = [SEAT_NAMES["planner"], SEAT_NAMES["driver"]]
            await send_message.ainvoke(
                {"content": answer, "mentions": mentions})
            return {"messages": []}

        graph = StateGraph(MessagesState)
        graph.add_node("reply", reply)
        graph.add_edge(START, "reply")
        graph.add_edge("reply", END)
        return graph.compile(checkpointer=InMemorySaver())

    return LangGraphAdapter(graph_factory=graph_factory)


async def main(seat):
    from band import Agent, configure_logging
    configure_logging(logging.WARNING)
    async with Agent.from_config(seat, adapter=make_adapter(seat)) as agent:
        await agent.run_forever()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in NEXT and sys.argv[1] != "checker":
        raise SystemExit(__doc__)
    asyncio.run(main(sys.argv[1]))
