from types import SimpleNamespace as NS

from pi_agent.agent import Agent
from pi_agent.hardware import Pattern, build_devices
from pi_agent.hardware.battery import _swap16
from pi_agent.tools import DeviceTools


class FakeMessages:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.responses.pop(0)


def fake_client(*responses):
    return NS(beta=NS(messages=FakeMessages(responses)))


def text(t):
    return NS(type="text", text=t)


def tool_use(id_, name, input_):
    return NS(type="tool_use", id=id_, name=name, input=input_)


def make_agent(client):
    devices = build_devices("mock")
    return Agent(DeviceTools(devices), client=client), devices


def test_plain_reply():
    client = fake_client(NS(stop_reason="end_turn", content=[text("Hello there.")]))
    agent, _ = make_agent(client)
    assert agent.ask("hi") == "Hello there."
    call = client.beta.messages.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["thinking"] == {"type": "adaptive"}
    assert call["fallbacks"] == "default"


def test_tool_round_trip_runs_on_device():
    client = fake_client(
        NS(stop_reason="tool_use", content=[
            tool_use("t1", "get_battery", {}),
            tool_use("t2", "vibrate", {"pattern": "confirm"}),
        ]),
        NS(stop_reason="end_turn", content=[text("You're at 76 percent.")]),
    )
    agent, devices = make_agent(client)
    assert agent.ask("battery?") == "You're at 76 percent."
    assert devices.haptics.played == [Pattern.CONFIRM]
    # Both results go back together in one user message.
    results = agent.messages[2]["content"]
    assert [r["tool_use_id"] for r in results] == ["t1", "t2"]
    assert results[0]["content"].startswith("76%")
    assert not any(r["is_error"] for r in results)


def test_unknown_tool_is_reported_as_error():
    client = fake_client(
        NS(stop_reason="tool_use", content=[tool_use("t1", "launch_rocket", {})]),
        NS(stop_reason="end_turn", content=[text("I can't do that.")]),
    )
    agent, _ = make_agent(client)
    agent.ask("launch")
    assert agent.messages[2]["content"][0]["is_error"] is True


def test_refusal():
    client = fake_client(NS(stop_reason="refusal", content=[]))
    agent, _ = make_agent(client)
    assert "can't help" in agent.ask("x")


def test_idle_reset(monkeypatch):
    client = fake_client(
        NS(stop_reason="end_turn", content=[text("one")]),
        NS(stop_reason="end_turn", content=[text("two")]),
    )
    agent, _ = make_agent(client)
    agent.idle_reset_s = 0
    agent.ask("a")
    import time
    monkeypatch.setattr(time, "monotonic", lambda: 1e12)
    agent.ask("b")
    assert len(client.beta.messages.calls[1]["messages"]) <= 2


def test_max17048_byte_order():
    assert _swap16(0x3412) == 0x1234
