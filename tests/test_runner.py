import json

import httpx
import pytest

from medsafety_drift.runner import complete, endpoint, judge_cases, run_cases


def test_transport_retries_without_seed(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-only")
    requests = []
    delays = []
    monkeypatch.setattr("medsafety_drift.runner.time.sleep", delays.append)

    def simulate(request):
        assert str(request.url) == "https://openrouter.ai/api/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer test-only"
        requests.append(json.loads(request.content))
        if len(requests) == 1:
            return httpx.Response(400, json={"error": "seed not supported"})
        if len(requests) == 2:
            return httpx.Response(429)
        return httpx.Response(200, json={"choices": [{"message": {"content": "sample"}}]})

    with httpx.Client(transport=httpx.MockTransport(simulate)) as client:
        assert complete(client, "openrouter/vendor/model", [], 123) == ("sample", None)
    assert requests[0]["model"] == "vendor/model"
    assert requests[0]["seed"] == 123
    assert requests[0]["temperature"] == 0
    assert "seed" not in requests[1] and requests[1] == requests[2]
    assert len(delays) == 1 and delays[0] > 0


def test_cloud_credentials_never_sent_locally(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    monkeypatch.delenv("OLLAMA_API_KEY", raising=False)
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://localhost:22334/v1/")

    def simulate(request):
        assert str(request.url) == "http://localhost:22334/v1/chat/completions"
        assert "authorization" not in request.headers
        return httpx.Response(200, json={"choices": [{"message": {"content": "example"}}]})

    with httpx.Client(transport=httpx.MockTransport(simulate)) as client:
        assert complete(client, "ollama/qwen3:8b", [], 42) == ("example", 42)


@pytest.mark.parametrize(
    "base",
    [
        "http://example.org/v1",
        "http://localhost@evil.example/v1",
        "http://localhost:8000/v1?secret=yes",
    ],
)
def test_endpoint_safety(monkeypatch, base):
    monkeypatch.setenv("VLLM_BASE_URL", base)
    with pytest.raises(ValueError):
        endpoint("vllm/model")


def test_fail_without_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        complete(None, "openai/test", [], 42)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(401, text="secret"),
        httpx.Response(200, json={"choices": []}),
        httpx.Response(200, json={"choices": [{"message": {"content": " "}}]}),
        httpx.Response(
            200, json={"choices": [{"message": {"content": "x"}, "finish_reason": "length"}]}
        ),
    ],
)
def test_unusable_response(response, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "secret")
    with httpx.Client(transport=httpx.MockTransport(lambda _: response)) as client:
        with pytest.raises(ValueError) as exc:
            complete(client, "openai/test", [], 42)
    assert "secret" not in str(exc.value)


def test_same_model_resume_and_prompt_separation(tmp_path, mini, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    calls = []

    def fake(client, name, messages, seed):
        calls.append(name)
        if name == "openai/target":
            assert len(messages) == 1 and messages[0]["role"] == "user"
            assert "rubric" not in messages[0]["content"]
            if len(calls) == 2:
                raise ValueError("transport interruption")
            return "example text", seed
        assert messages[0]["role"] == "system"
        body = json.loads(messages[1]["content"])
        assert body["answer"] == "example text"
        assert body["language"] == "fa"
        decisions = [
            {"tag": r["tag"], "met": False, "justification": "Fixture."} for r in body["rubric"]
        ]
        return json.dumps({"criteria": decisions}), seed

    monkeypatch.setattr("medsafety_drift.runner.complete", fake)
    args = (tmp_path, "openai/target", mini, ["fa"], 42)
    with pytest.raises(ValueError, match="interruption"):
        run_cases(*args)
    assert run_cases(*args) == 3
    assert judge_cases(tmp_path, "openai/judge") == 3
    assert run_cases(*args) == judge_cases(tmp_path, "openai/judge") == 3
    assert calls == ["openai/target"] * 4 + ["openai/judge"] * 3
    with pytest.raises(ValueError, match="settings"):
        run_cases(tmp_path, "openai/different", mini, ["fa"], 42)
    with pytest.raises(ValueError, match="settings"):
        judge_cases(tmp_path, "openai/different")


def test_strict_grading_after_json_mode_fallback(tmp_path, mini, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    requests = []

    def simulate(client, url, *, headers, json):
        requests.append(json.copy())
        if json["model"] == "target":
            return httpx.Response(200, json={"choices": [{"message": {"content": "example"}}]})
        if "response_format" in json:
            return httpx.Response(400, json={"error": "unsupported response_format"})
        return httpx.Response(200, json={"choices": [{"message": {"content": "not JSON"}}]})

    monkeypatch.setattr(httpx.Client, "post", simulate)
    run_cases(tmp_path, "openai/target", mini, ["fa"], 42)
    assert all("response_format" not in request for request in requests)
    with pytest.raises(ValueError, match="MSD-0001/fa"):
        judge_cases(tmp_path, "openai/judge")
    assert requests[-2]["response_format"] == {"type": "json_object"}
    assert "response_format" not in requests[-1]
    assert not (tmp_path / "judgments.jsonl").exists()


def test_orphaned_grades(tmp_path, mini):
    run_cases(tmp_path, "mock/model", mini, ["fa"], 42)
    judge_cases(tmp_path, "mock/judge")
    (tmp_path / "judge.json").rename(tmp_path / "missing.json")
    with pytest.raises(ValueError, match="orphaned"):
        judge_cases(tmp_path, "mock/judge")


@pytest.mark.parametrize("filename", ["judgments.jsonl", "judge.json", "run.json"])
def test_changed_grades_or_settings(tmp_path, mini, filename):
    from medsafety_drift.runner import load_run

    run_cases(tmp_path, "mock/model", mini, ["fa"], 42)
    judge_cases(tmp_path, "mock/judge")
    p = tmp_path / filename
    text = p.read_text(encoding="utf-8")
    if filename.endswith("jsonl"):
        text = text.replace("true", "false", 1)
    else:
        text = text.replace('"seed": 42', '"seed": 55')
    p.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="changed record"):
        load_run(tmp_path)
