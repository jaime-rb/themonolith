from __future__ import annotations

from fastapi.testclient import TestClient

from app.engines.speaking.evaluator import count_words, evaluate_speaking

GOOD_TRANSCRIPT = (
    "I think public transport is really important for cities, because it reduces congestion "
    "and gives people without cars a way to travel. However, I also believe that the service "
    "must be reliable, otherwise people simply go back to driving. For example, when I lived "
    "in a smaller town, the buses stopped at eight in the evening, so nobody used them. "
    "On the other hand, in the city where I study now, the metro runs until midnight, and "
    "that makes a real difference. If the council invested more, I am sure that more people "
    "would leave their cars at home."
)

WEAK_TRANSCRIPT = (
    "um I like it because um it is good and um it is nice you know I think it is very good "
    "and um I do not know really it is okay"
)


def _task() -> dict:
    return {
        "min_words": 80,
        "speaking_seconds": 90,
        "criteria": [
            "Grammatical Resource",
            "Lexical Resource",
            "Discourse Management",
            "Pronunciation",
            "Interactive Communication",
        ],
    }


def test_count_words():
    assert count_words("I think it's fine.") == 4


def test_strong_answer_scores_higher_than_filler_heavy_answer():
    strong = evaluate_speaking(
        transcript=GOOD_TRANSCRIPT, duration_seconds=75, task=_task(), level="B2"
    )
    weak = evaluate_speaking(
        transcript=WEAK_TRANSCRIPT, duration_seconds=20, task=_task(), level="B2"
    )
    assert strong.overall["band"] > weak.overall["band"]
    assert strong.overall["confidence"] == "low"


def test_pronunciation_is_never_scored():
    evaluation = evaluate_speaking(
        transcript=GOOD_TRANSCRIPT, duration_seconds=75, task=_task(), level="B2"
    )
    pronunciation = next(
        item for item in evaluation.criteria if item.criterion == "Pronunciation"
    )
    assert pronunciation.band is None
    assert pronunciation.measured is False
    assert "acoustic" in pronunciation.comment
    assert "Pronunciation is not assessed" in evaluation.overall["summary"]


def test_fluency_uses_speech_rate():
    evaluation = evaluate_speaking(
        transcript=GOOD_TRANSCRIPT, duration_seconds=40, task=_task(), level="B2"
    )
    interaction = next(
        item for item in evaluation.criteria if item.criterion == "Interactive Communication"
    )
    assert "words per minute" in interaction.comment
    assert evaluation.statistics["words_per_minute"] > 100


def test_fillers_are_detected_and_penalised():
    weak = evaluate_speaking(
        transcript=WEAK_TRANSCRIPT, duration_seconds=25, task=_task(), level="B2"
    )
    lexical = next(item for item in weak.criteria if item.criterion == "Lexical Resource")
    assert weak.statistics["filler_total"] >= 4
    assert "Fillers used" in lexical.comment


def test_discourse_management_penalises_short_answers():
    short = evaluate_speaking(
        transcript="I like the city because it is busy.", duration_seconds=5, task=_task(), level="B2"
    )
    discourse = next(
        item for item in short.criteria if item.criterion == "Discourse Management"
    )
    assert discourse.band <= 3.0
    assert "below the 80-word target" in discourse.comment


def test_evaluation_is_deterministic():
    first = evaluate_speaking(
        transcript=GOOD_TRANSCRIPT, duration_seconds=75, task=_task(), level="C1"
    )
    second = evaluate_speaking(
        transcript=GOOD_TRANSCRIPT, duration_seconds=75, task=_task(), level="C1"
    )
    assert first.as_dict()["criteria"] == second.as_dict()["criteria"]


def test_speaking_tasks_are_listed(client: TestClient):
    for level in ["A2", "B1", "B2", "C1", "C2"]:
        response = client.get("/api/speaking/tasks", params={"level": level})
        assert response.status_code == 200
        tasks = response.json()
        assert len(tasks) >= 2, level
        assert all(task["prompts"] for task in tasks)
        assert all(task["speaking_seconds"] > 0 for task in tasks)
        assert all(task["criteria"] for task in tasks)


def test_submit_speaking_without_audio(client: TestClient):
    task = client.get("/api/speaking/tasks", params={"level": "B2"}).json()[0]
    response = client.post(
        "/api/speaking/submissions",
        data={
            "task_id": task["id"],
            "transcript": GOOD_TRANSCRIPT,
            "duration_seconds": "75",
            "transcript_source": "MANUAL",
            "audio_consent": "false",
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["has_audio"] is False
    assert body["word_count"] == count_words(GOOD_TRANSCRIPT)
    assert body["evaluation"]["overall"]["band"] > 0
    assert len(body["evaluation"]["criteria"]) == len(task["criteria"])


def test_submit_speaking_rejects_short_transcript(client: TestClient):
    task = client.get("/api/speaking/tasks", params={"level": "B1"}).json()[0]
    response = client.post(
        "/api/speaking/submissions",
        data={"task_id": task["id"], "transcript": "too short", "duration_seconds": "10"},
    )
    assert response.status_code == 422
    assert "at least" in response.json()["detail"]


def test_submit_speaking_rejects_unknown_task(client: TestClient):
    response = client.post(
        "/api/speaking/submissions",
        data={"task_id": "NOPE", "transcript": GOOD_TRANSCRIPT, "duration_seconds": "60"},
    )
    assert response.status_code == 404


def test_audio_is_only_stored_with_consent(client: TestClient):
    task = client.get("/api/speaking/tasks", params={"level": "C1"}).json()[0]
    fake_audio = ("RIFF" + "0" * 40).encode()

    without = client.post(
        "/api/speaking/submissions",
        data={
            "task_id": task["id"],
            "transcript": GOOD_TRANSCRIPT,
            "duration_seconds": "70",
            "audio_consent": "false",
        },
        files={"audio": ("take.webm", fake_audio, "audio/webm")},
    )
    assert without.status_code == 201, without.text
    assert without.json()["has_audio"] is False

    with_consent = client.post(
        "/api/speaking/submissions",
        data={
            "task_id": task["id"],
            "transcript": GOOD_TRANSCRIPT,
            "duration_seconds": "70",
            "audio_consent": "true",
        },
        files={"audio": ("take.webm", fake_audio, "audio/webm")},
    )
    assert with_consent.status_code == 201, with_consent.text
    body = with_consent.json()
    assert body["has_audio"] is True
    assert body["audio_bytes"] == len(fake_audio)

    # Deleting the submission removes the evaluation and the file reference.
    assert client.delete(f"/api/speaking/submissions/{body['id']}").status_code == 204
    assert client.get(f"/api/speaking/submissions/{body['id']}").status_code == 404


def test_rejects_unsupported_audio_type(client: TestClient):
    task = client.get("/api/speaking/tasks", params={"level": "B1"}).json()[0]
    response = client.post(
        "/api/speaking/submissions",
        data={
            "task_id": task["id"],
            "transcript": GOOD_TRANSCRIPT,
            "duration_seconds": "60",
            "audio_consent": "true",
        },
        files={"audio": ("take.txt", b"not audio", "text/plain")},
    )
    assert response.status_code == 422
    assert "Unsupported audio type" in response.json()["detail"]


def test_deleting_all_audio_keeps_evaluations(client: TestClient):
    task = client.get("/api/speaking/tasks", params={"level": "B1"}).json()[0]
    created = client.post(
        "/api/speaking/submissions",
        data={
            "task_id": task["id"],
            "transcript": GOOD_TRANSCRIPT,
            "duration_seconds": "80",
            "audio_consent": "true",
        },
        files={"audio": ("take.webm", b"RIFF" + b"0" * 20, "audio/webm")},
    ).json()
    assert created["has_audio"] is True

    response = client.delete("/api/speaking/audio")
    assert response.status_code == 200
    assert response.json()["removed"] >= 1

    kept = client.get(f"/api/speaking/submissions/{created['id']}")
    assert kept.status_code == 200
    assert kept.json()["has_audio"] is False


def test_speaking_stats_exclude_unmeasured_criteria(client: TestClient):
    stats = client.get("/api/speaking/stats", params={"level": "B2"}).json()
    assert stats["submissions"] >= 1
    names = {row["criterion"] for row in stats["criteria"]}
    assert "Pronunciation" not in names
    assert "Lexical Resource" in names


def test_speaking_is_isolated_between_profiles(
    client: TestClient, other_profile_client: TestClient
):
    mine = client.get("/api/speaking/submissions", params={"level": "B2"}).json()
    theirs = other_profile_client.get("/api/speaking/submissions", params={"level": "B2"}).json()
    assert mine
    assert theirs == []
    assert (
        other_profile_client.get(f"/api/speaking/submissions/{mine[0]['id']}").status_code == 404
    )
