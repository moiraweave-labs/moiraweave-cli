import json
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from moira_cli import main

runner = CliRunner()
sid = "4f09316b-dfa9-48e1-a07c-0c3ebb22a29e"


@pytest.fixture
def request_json(monkeypatch):
    mock = Mock()
    monkeypatch.setattr(main, "_request_json", mock)
    return mock


@pytest.mark.parametrize(
    "count,code", [(0, 0), (12, 3), (None, 1), (-1, 1), (True, 1), ("0", 1)]
)
def test_check(request_json, count, code):
    request_json.return_value = {"count": count, "message": "secret"}
    result = runner.invoke(
        main.app, ["schedule", "check", "--json", "--api-url", "http://localhost:8100/"]
    )
    assert result.exit_code == code
    assert "secret" not in result.output
    if code != 1:
        assert json.loads(result.stdout) == {"count": count}
    request_json.assert_called_once_with(
        "GET", "http://localhost:8100/v1/schedules/attention"
    )


@pytest.mark.parametrize("args", [[], ["--json"]])
def test_incidents(request_json, args):
    request_json.return_value = {
        "data": [
            dict(
                agent_name="docs",
                session_id=sid,
                state="failed",
                next_at="2026-12-17T10:00:00Z",
                attention_reason="dispatch_failed",
                message="secret",
                extra="secret",
            )
        ]
    }
    result = runner.invoke(
        main.app,
        [
            "schedule",
            "list",
            "--agent",
            "a & b",
            "--attention",
            "--limit",
            "3",
            "--offset",
            "6",
            *args,
        ],
    )
    assert result.exit_code == 0
    assert "dispatch_failed" in result.stdout and "secret" not in result.output
    if args:
        assert json.loads(result.stdout)[0]["session_id"] == sid
    assert request_json.call_args.args[1].endswith(
        "/v1/schedules?state=attention&limit=3&offset=6&agent=a+%26+b"
    )


def test_pause(request_json):
    request_json.return_value = {"state": "paused", "message": "secret"}
    result = runner.invoke(main.app, ["schedule", "pause", "docs", sid])
    assert result.exit_code == 0 and "secret" not in result.output
    method, url = request_json.call_args.args
    assert method == "POST" and url.endswith(
        f"/v1/agents/docs/sessions/{sid}/schedule/pause"
    )
    request_json.return_value = {"state": "active"}
    assert runner.invoke(main.app, ["schedule", "pause", "docs", sid]).exit_code == 1


def test_resume(request_json):
    request_json.return_value = {"state": "active", "message": "secret"}
    at = "2099-01-01T10:00:00+05:30"
    args = ["schedule", "resume", "docs", sid, "--at", at]
    result = runner.invoke(main.app, args)
    assert (
        result.exit_code == 0 and at in result.stdout and "secret" not in result.output
    )
    method, url, payload = request_json.call_args.args
    assert method == "POST" and url.endswith(
        f"/v1/agents/docs/sessions/{sid}/schedule/resume"
    )
    assert payload == {"next_at": at}
    request_json.return_value = {"state": "paused"}
    assert runner.invoke(main.app, args).exit_code == 1


@pytest.mark.parametrize(
    "at", ["invalid", "2099-10-10T00:00:00", "2000-01-01T10:00:00Z"]
)
def test_resume_requires_future_time_with_offset(request_json, at):
    assert (
        runner.invoke(
            main.app, ["schedule", "resume", "docs", sid, "--at", at]
        ).exit_code
        == 1
    )
    request_json.assert_not_called()
