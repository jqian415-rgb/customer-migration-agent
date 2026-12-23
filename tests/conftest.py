import copy
import itertools
from types import SimpleNamespace as NS

import pytest

from evals.faults import good_plan
from evals.generate import ROOT
from migration_agent.export import Export
from migration_agent.llm import Usage

_ids = itertools.count()


def call(name, inp):
    return NS(type="tool_use", id=f"toolu_{next(_ids)}", name=name, input=inp)


def reply(*blocks, stop="tool_use"):
    return NS(content=list(blocks), stop_reason=stop, usage=NS(input_tokens=10, output_tokens=5))


class FakeLLM:
    """Plays back scripted replies; keeps every request for inspection."""

    model = "fake"

    def __init__(self, *replies):
        self.replies, self.requests, self.usage = list(replies), [], Usage()

    def create(self, *, system, messages, tools, label=""):
        self.requests.append({"system": system, "messages": list(messages), "tools": tools, "label": label})
        r = self.replies.pop(0)
        return r(self.requests[-1]) if callable(r) else r


@pytest.fixture(scope="session")
def export():
    return Export(ROOT / "examples/larkfield")


@pytest.fixture(scope="session")
def control():
    return Export(ROOT / "examples/pinebrook")


@pytest.fixture(scope="session")
def _good(export):
    return good_plan(export)


@pytest.fixture
def good(_good):
    return copy.deepcopy(_good)
