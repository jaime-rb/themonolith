from __future__ import annotations

from fastapi.testclient import TestClient

from app.engines.writing.evaluator import count_words, evaluate_writing

B1_TASK = {
    "id": "B1-WRITE-EMAIL-01",
    "part": 1,
    "task_type": "EMAIL",
    "min_words": 100,
    "max_words": 120,
    "criteria": ["Content", "Communicative Achievement", "Organisation", "Language"],
    "content_checks": [
        {"id": "greeting", "description": "greeting", "any_of": ["hi", "hello", "dear"]},
        {
            "id": "activities",
            "description": "activities",
            "any_of": ["we could", "we can", "how about", "let's"],
        },
        {"id": "closing", "description": "closing", "any_of": ["see you", "best wishes"]},
    ],
}

GOOD_EMAIL = (
    "Hi Alex,\n\n"
    "I am really happy that you are coming next month. We could visit the old town on Saturday "
    "and then have dinner near the river. If you prefer, we can also go to the new museum, "
    "because it is very interesting and close to my flat. The museum has a small cafe where we "
    "can have lunch, and there is a market on Sunday morning that you would enjoy."
    "\n\n"
    "You should bring a warm jacket, although it is usually sunny. Don't forget your camera, "
    "since the views from the castle are excellent and you will want to take photos. I can meet "
    "you at the station if you tell me the time of your train, and then we can walk to my house "
    "together."
    "\n\n"
    "See you soon,\nAna"
)

WEAK_EMAIL = "hi i think is good because very nice stuff i like it alot. bye"


def test_count_words_ignores_punctuation():
    assert count_words("Hello, world! It's fine.") == 4
    assert count_words("") == 0


def test_good_email_scores_higher_than_weak_one():
    strong = evaluate_writing(text=GOOD_EMAIL, task=B1_TASK, level="B1")
    weak = evaluate_writing(text=WEAK_EMAIL, task=B1_TASK, level="B1")

    assert strong.overall["band"] > weak.overall["band"]
    assert strong.overall["confidence"] == "low"
    assert "not an official Cambridge score" in str(strong.overall["disclaimer"])


def test_content_matches_required_points_with_evidence():
    evaluation = evaluate_writing(text=GOOD_EMAIL, task=B1_TASK, level="B1")
    content = next(item for item in evaluation.criteria if item.criterion == "Content")
    assert content.band >= 3.5
    assert content.evidence
    assert "Covers" in content.comment


def test_missing_points_lower_the_content_band():
    text = GOOD_EMAIL.replace("See you soon", "Anyway").replace("we could", "maybe")
    evaluation = evaluate_writing(text=text, task=B1_TASK, level="B1")
    content = next(item for item in evaluation.criteria if item.criterion == "Content")
    assert content.band < 4.0
    assert "Not clearly addressed" in content.comment


def test_short_text_is_penalised_on_content():
    evaluation = evaluate_writing(text=WEAK_EMAIL, task=B1_TASK, level="B1")
    content = next(item for item in evaluation.criteria if item.criterion == "Content")
    assert content.band <= 2.5
    assert "100-120" in content.comment


def test_language_flags_likely_spelling_and_lowercase_pronoun():
    evaluation = evaluate_writing(text=WEAK_EMAIL, task=B1_TASK, level="B1")
    language = next(item for item in evaluation.criteria if item.criterion == "Language")
    assert "alot" in language.comment
    assert "Lowercase" in language.comment or "lowercase" in language.comment
    assert language.band <= 2.5


def test_register_flags_contractions_and_informal_words_in_essay():
    task = {
        "task_type": "ESSAY",
        "min_words": 60,
        "max_words": 90,
        "criteria": ["Content", "Communicative Achievement", "Organisation", "Language"],
        "content_checks": [],
    }
    text = (
        "I don't think it's a good idea because it's really expensive and stuff. "
        "It's gonna be a problem for a lot of people. However, we can change it. "
        "Therefore, I believe the plan should be reviewed before it is approved."
    )
    evaluation = evaluate_writing(text=text, task=task, level="B2")
    communicative = next(
        item for item in evaluation.criteria if item.criterion == "Communicative Achievement"
    )
    assert "Contractions" in communicative.comment
    assert "Informal" in communicative.comment


def test_organisation_rewards_linkers_and_paragraphs():
    task = {
        "task_type": "ESSAY",
        "min_words": 40,
        "max_words": 400,
        "criteria": ["Content", "Communicative Achievement", "Organisation", "Language"],
        "content_checks": [],
    }
    linked = (
        "Online learning offers flexibility for students.\n\n"
        "However, it reduces contact with teachers.\n\n"
        "Moreover, access from anywhere is valuable.\n\n"
        "Therefore, institutions should combine both models."
    )
    plain = "Online learning is good. It is flexible. Some people like it. Others do not."
    organised = evaluate_writing(text=linked, task=task, level="B2")
    unstructured = evaluate_writing(text=plain, task=task, level="B2")
    organised_score = next(item for item in organised.criteria if item.criterion == "Organisation")
    plain_score = next(item for item in unstructured.criteria if item.criterion == "Organisation")
    assert organised_score.band > plain_score.band


def test_a2_uses_three_criteria():
    task = {
        "task_type": "EMAIL",
        "min_words": 20,
        "max_words": 35,
        "criteria": ["Content", "Organisation", "Language"],
        "content_checks": [],
    }
    evaluation = evaluate_writing(text=WEAK_EMAIL, task=task, level="A2")
    assert [item.criterion for item in evaluation.criteria] == [
        "Content",
        "Organisation",
        "Language",
    ]


def test_evaluation_is_deterministic():
    first = evaluate_writing(text=GOOD_EMAIL, task=B1_TASK, level="B1")
    second = evaluate_writing(text=GOOD_EMAIL, task=B1_TASK, level="B1")
    assert first.as_dict()["criteria"] == second.as_dict()["criteria"]
    assert first.as_dict()["overall"] == second.as_dict()["overall"]


def test_writing_tasks_are_available_per_level(client: TestClient):
    for level in ["A2", "B1", "B2", "C1", "C2"]:
        response = client.get("/api/writing/tasks", params={"level": level})
        assert response.status_code == 200, response.text
        tasks = response.json()
        assert len(tasks) >= 3, level
        assert all(task["level"] == level for task in tasks)
        assert all(task["min_words"] < task["max_words"] for task in tasks)
        assert all(task["criteria"] for task in tasks)


def test_submit_returns_criteria_and_evidence(client: TestClient):
    response = client.post(
        "/api/writing/submissions",
        json={"task_id": "B1-WRITE-EMAIL-01", "text": GOOD_EMAIL, "time_spent_seconds": 640},
    )
    assert response.status_code == 201, response.text
    body = response.json()

    assert body["word_count"] == count_words(GOOD_EMAIL)
    assert body["version"] == 1
    assert body["previous_id"] is None
    evaluation = body["evaluation"]
    assert {item["criterion"] for item in evaluation["criteria"]} == {
        "Content",
        "Communicative Achievement",
        "Organisation",
        "Language",
    }
    assert evaluation["overall"]["disclaimer"]
    assert evaluation["statistics"]["words"] == body["word_count"]


def test_submit_rejects_short_text(client: TestClient):
    response = client.post(
        "/api/writing/submissions", json={"task_id": "B1-WRITE-EMAIL-01", "text": "Too short."}
    )
    assert response.status_code == 422
    assert "at least" in response.json()["detail"]


def test_submit_rejects_unknown_task(client: TestClient):
    response = client.post(
        "/api/writing/submissions", json={"task_id": "NOPE", "text": GOOD_EMAIL}
    )
    assert response.status_code == 404


def test_revision_creates_a_new_version_and_comparison(client: TestClient):
    first = client.post(
        "/api/writing/submissions", json={"task_id": "B1-WRITE-EMAIL-01", "text": WEAK_EMAIL}
    ).json()

    improved = client.post(
        "/api/writing/submissions",
        json={
            "task_id": "B1-WRITE-EMAIL-01",
            "text": GOOD_EMAIL,
            "previous_id": first["id"],
        },
    )
    assert improved.status_code == 201, improved.text
    revision = improved.json()
    assert revision["version"] == 2
    assert revision["previous_id"] == first["id"]
    assert revision["root_id"] == first["id"]

    comparison = client.get(f"/api/writing/submissions/{revision['id']}/comparison")
    assert comparison.status_code == 200
    body = comparison.json()
    assert body["previous"] == first["id"]
    assert body["word_count"]["delta"] > 0
    assert body["overall"]["current"] > body["overall"]["previous"]
    assert body["changes"]
    assert all("delta" in change for change in body["changes"])


def test_revision_must_use_the_same_task(client: TestClient):
    first = client.post(
        "/api/writing/submissions", json={"task_id": "B1-WRITE-EMAIL-01", "text": GOOD_EMAIL}
    ).json()
    response = client.post(
        "/api/writing/submissions",
        json={"task_id": "B1-WRITE-ARTICLE-01", "text": GOOD_EMAIL, "previous_id": first["id"]},
    )
    assert response.status_code == 422


def test_writing_stats_and_insights(client: TestClient):
    stats = client.get("/api/writing/stats", params={"level": "B1"}).json()
    assert stats["submissions"] >= 1
    assert stats["criteria"]
    assert stats["trend"] in {"improving", "declining", "stable", "insufficient_data"}

    insights = client.get("/api/writing/insights", params={"level": "B1"}).json()
    assert insights["evaluated"] >= 1
    assert insights["disclaimer"]


def test_writing_is_isolated_between_profiles(
    client: TestClient, other_profile_client: TestClient
):
    mine = client.get("/api/writing/submissions", params={"level": "B1"}).json()
    theirs = other_profile_client.get("/api/writing/submissions", params={"level": "B1"}).json()
    assert mine
    assert theirs == []

    first = mine[0]
    forbidden = other_profile_client.get(f"/api/writing/submissions/{first['id']}")
    assert forbidden.status_code == 404
