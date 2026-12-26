"""What moves through the graph. A task goes in, a result comes out. Both have a fixed shape."""
from typing import Any, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field


class AskOwner(BaseModel):
    """Something only the owner may decide."""
    kind: str
    text: str
    why: str
    ref: str = ""
    data: dict[str, Any] = {}
    holds: bool = False


class Result(BaseModel):
    """What every agent gives back. An answer in another shape is an error, not a result."""
    model_config = ConfigDict(extra="forbid")
    status: Literal["done", "nothing_to_do", "waiting_for_owner"]
    summary: str = Field(max_length=500)
    data: dict[str, Any] = {}
    ask_owner: AskOwner | None = None


class Work(TypedDict, total=False):
    task: dict      # the row from the task list
    desk: dict      # the agent's own papers for this one task. The next task starts with an empty desk
    result: dict    # a Result


def result(status, summary, ask_owner=None, **data):
    return {"result": Result(status=status, summary=summary[:500], data=data, ask_owner=ask_owner).model_dump()}
