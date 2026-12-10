import os
import stat

from pi_agent.hardware import build_devices
from pi_agent.picoclaw import PicoClawBrain, clean_reply
from pi_agent.tools import DeviceTools


def test_clean_reply_strips_banner_and_mark():
    out = "\x1b[1m██ picoclaw ██\x1b[0m\n\n\U0001f99e It's 10°C with light rain in London.\n"
    assert clean_reply(out) == "It's 10°C with light rain in London."
    assert clean_reply("PicoClaw v0.3.1\n====\nHello there.\n") == "Hello there."


def test_brain_runs_picoclaw_and_reports_tools(tmp_path):
    fake = tmp_path / "picoclaw"
    fake.write_text(
        "#!/bin/sh\n"
        "echo '██╗ banner ╚═╝'\n"
        "echo '19:01:02 INF agent loop.go:1 > Tool call: web_search({\"q\":\"x\"}) tool=web_search'\n"
        "echo '19:01:03 INF agent loop.go:1 > Tool call: web_fetch({\"url\":\"u\"}) tool=web_fetch'\n"
        "printf '\\360\\237\\246\\236 Sunny, 18 degrees. session=%s\\n' \"$5\"\n"
        "echo '19:01:04 INF events x.go:1 > Runtime event: agent.turn.end'\n"
    )
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    brain = PicoClawBrain(DeviceTools(build_devices("mock")), binary=str(fake), workspace=str(tmp_path / "dev"))
    main = tmp_path / "main"
    (main / "memory").mkdir(parents=True)
    (main / "sessions").mkdir()
    (main / "SOUL.md").write_text("calm")
    brain.prepare_workspace(str(main))
    assert (tmp_path / "dev" / "SOUL.md").read_text() == "calm"
    assert (tmp_path / "dev" / "memory").is_symlink() and not (tmp_path / "dev" / "sessions").exists()
    assert brain.env["PICOCLAW_AGENTS_DEFAULTS_WORKSPACE"] == str(tmp_path / "dev")
    tools = []
    reply = brain.ask("weather?", on_tool=lambda n, a: tools.append(n))
    assert reply.startswith("Sunny, 18 degrees.") and brain.session in reply
    assert tools == ["web_search", "web_fetch"]
    first = brain.session
    brain.reset()
    assert brain.session != first


def test_brain_failure_raises(tmp_path):
    fake = tmp_path / "picoclaw"
    fake.write_text("#!/bin/sh\nexit 3\n")
    fake.chmod(0o755)
    brain = PicoClawBrain(DeviceTools(build_devices("mock")), binary=str(fake))
    try:
        brain.ask("hi")
    except RuntimeError:
        pass
    else:
        raise AssertionError("expected RuntimeError")
