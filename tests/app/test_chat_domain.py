"""Domain chat: projects, fork, context (needs DATABASE_URL)."""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import Generator
from datetime import datetime
from unittest.mock import patch

import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.models import ChatSession, Message, Project, User
from app.db.session import get_engine
from app.main import app
from app.services import chat_sessions as chat_svc
from app.services import messages as messages_svc
from app.services import projects as projects_svc
from app.services.errors import ConflictError, ForbiddenError, ServiceError

load_dotenv()

pytestmark = pytest.mark.skipif(
    not os.getenv("DATABASE_URL"),
    reason="DATABASE_URL required",
)


@pytest.fixture()
def db() -> Generator[Session, None, None]:
    get_settings.cache_clear()
    import app.db.session as db_session

    db_session._engine = None
    db_session._SessionLocal = None
    SessionLocal = sessionmaker(bind=get_engine(), autoflush=False, autocommit=False)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def user(db: Session) -> User:
    email = f"chat-test-{uuid.uuid4().hex[:8]}@example.com"
    u = User(email=email, email_verified=True, name="Chat Tester", status="active")
    db.add(u)
    db.commit()
    db.refresh(u)
    yield u
    # cleanup: subs first (FK to messages), then messages, mains, projects, user
    subs = db.scalars(
        select(ChatSession).where(
            ChatSession.user_id == u.id,
            ChatSession.is_main.is_(False),
        )
    ).all()
    for s in subs:
        db.execute(delete(Message).where(Message.session_id == s.id))
        db.delete(s)
    db.flush()
    mains = db.scalars(
        select(ChatSession).where(
            ChatSession.user_id == u.id,
            ChatSession.is_main.is_(True),
        )
    ).all()
    for s in mains:
        db.execute(delete(Message).where(Message.session_id == s.id))
        db.delete(s)
    db.flush()
    db.execute(delete(Project).where(Project.user_id == u.id))
    db.execute(delete(User).where(User.id == u.id))
    db.commit()


def test_project_immutable_link_and_delete_conflict(db: Session, user: User) -> None:
    project = projects_svc.create_project(db, user.id, name="P1", icon="code")
    db.commit()
    db.refresh(project)
    assert project.icon == "code"

    session = chat_svc.create_main_session(
        db, user.id, title="S1", project_id=project.id
    )
    db.commit()
    assert session.project_id == project.id

    with pytest.raises(ConflictError):
        projects_svc.delete_project(db, user.id, project.id)


def test_project_icon_default_and_patch(db: Session, user: User) -> None:
    project = projects_svc.create_project(db, user.id, name="icons")
    db.commit()
    db.refresh(project)
    assert project.icon == "folder"

    updated = projects_svc.update_project(db, user.id, project.id, icon="rocket")
    db.commit()
    assert updated.icon == "rocket"


def test_search_sessions_title_and_message(db: Session, user: User) -> None:
    main = chat_svc.create_main_session(db, user.id, title="Giá vàng SJC")
    other = chat_svc.create_main_session(db, user.id, title="Thời tiết Hà Nội")
    messages_svc.add_message(
        db, other, role="user", content="Hôm nay mưa to ở Sài Gòn không?"
    )
    db.commit()

    hits, has_more = chat_svc.search_sessions(db, user.id, q="vàng", scope="title")
    assert has_more is False
    assert len(hits) == 1
    assert hits[0].session.id == main.id
    assert hits[0].match_in == "title"
    assert hits[0].message_id is None

    hits2, _ = chat_svc.search_sessions(db, user.id, q="Sài Gòn", scope="messages")
    assert len(hits2) == 1
    assert hits2[0].session.id == other.id
    assert hits2[0].match_in == "message"
    assert hits2[0].message_id is not None
    assert "Sài Gòn" in hits2[0].snippet

    # Title ưu tiên hơn message nếu cùng session vừa title vừa content.
    messages_svc.add_message(db, main, role="user", content="hỏi thêm về vàng")
    db.commit()
    hits3, _ = chat_svc.search_sessions(db, user.id, q="vàng", scope="all")
    by_id = {h.session.id: h for h in hits3}
    assert by_id[main.id].match_in == "title"

    with pytest.raises(ServiceError):
        chat_svc.search_sessions(db, user.id, q="a")


def test_fork_and_context_assembly(db: Session, user: User) -> None:
    import time

    main = chat_svc.create_main_session(db, user.id, title="main")
    m1 = messages_svc.add_message(db, main, role="user", content="hello")
    time.sleep(0.02)
    m2 = messages_svc.add_message(db, main, role="assistant", content="hi")
    time.sleep(0.02)
    messages_svc.add_message(db, main, role="user", content="later")
    db.commit()

    sub = chat_svc.fork_subsession(db, user.id, main.id, forked_from_message_id=m2.id)
    messages_svc.add_message(db, sub, role="user", content="branch q")
    db.commit()

    ctx = chat_svc.assemble_context_messages(db, sub)
    texts = [m.content for m in ctx]
    assert texts == ["hello", "hi", "branch q"]
    assert "later" not in texts

    with pytest.raises(ForbiddenError):
        chat_svc.fork_subsession(db, user.id, sub.id, forked_from_message_id=m1.id)


def test_edit_latest_stays_on_main(db: Session, user: User) -> None:
    main = chat_svc.create_main_session(db, user.id)
    u1 = messages_svc.add_message(db, main, role="user", content="old")
    db.commit()
    target_session, msg = messages_svc.prepare_edit_target(
        db, user.id, main.id, u1.id, new_content="new"
    )
    db.commit()
    assert target_session.id == main.id
    assert msg.id == u1.id
    assert msg.content == "new"


def test_edit_old_forks_subsession(db: Session, user: User) -> None:
    main = chat_svc.create_main_session(db, user.id)
    u1 = messages_svc.add_message(db, main, role="user", content="first")
    messages_svc.add_message(db, main, role="assistant", content="resp")
    messages_svc.add_message(db, main, role="user", content="second")
    db.commit()
    target_session, msg = messages_svc.prepare_edit_target(
        db, user.id, main.id, u1.id, new_content="first-edited"
    )
    db.commit()
    assert target_session.is_main is False
    assert target_session.parent_session_id == main.id
    assert msg.content == "first-edited"


def test_api_requires_auth() -> None:
    client = TestClient(app)
    assert client.get("/api/v1/projects").status_code == 401
    assert client.get("/api/v1/chat/sessions").status_code == 401


async def _fake_agent_events(**kwargs):
    yield {
        "event": "step_started",
        "data": {
            "step_id": "1",
            "kind": "route",
            "name": "orchestrator",
            "title": "orchestrator",
        },
    }
    yield {
        "event": "step_finished",
        "data": {
            "step_id": "1",
            "kind": "route",
            "name": "orchestrator",
            "status": "ok",
            "summary": "route=direct",
        },
    }
    yield {
        "event": "message_completed",
        "data": {
            "content": "hello from mock",
            "run_id": "run-1",
            "steps": [
                {
                    "step_id": "1",
                    "kind": "route",
                    "name": "orchestrator",
                    "status": "ok",
                }
            ],
        },
    }


def test_sse_message_with_mocked_agent(db: Session, user: User, monkeypatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter")
    main = chat_svc.create_main_session(db, user.id, title="sse")
    db.commit()

    from app.api.deps import get_current_user
    from app.db.session import get_db

    def override_user():
        return user

    def override_db():
        yield db

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_db] = override_db
    try:
        with patch(
            "app.services.chat_runs.iter_agent_events",
            new=_fake_agent_events,
        ):
            client = TestClient(app)
            with client.stream(
                "POST",
                f"/api/v1/chat/sessions/{main.id}/messages",
                json={"content": "hi agent"},
            ) as resp:
                assert resp.status_code == 200
                body = "".join(resp.iter_text())
            assert "event: run_started" in body
            assert "event: step_started" in body
            assert "event: message_completed" in body
            assert "hello from mock" in body
            assert "event: done" in body
            assert "event: session_updated" not in body
    finally:
        app.dependency_overrides.clear()

    db.expire_all()
    db.refresh(main)
    assert main.run_status == "completed"
    assert main.active_run_id is None
    msgs = chat_svc.list_session_messages(db, main)
    assert any(m.role == "assistant" and m.content == "hello from mock" for m in msgs)


def test_sse_autotitle_on_first_message(db: Session, user: User, monkeypatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter")
    main = chat_svc.create_main_session(db, user.id, title=None)
    db.commit()

    from app.api.deps import get_current_user
    from app.db.session import get_db

    def override_user():
        return user

    def override_db():
        yield db

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_db] = override_db
    try:
        with (
            patch(
                "app.services.chat_runs.iter_agent_events",
                new=_fake_agent_events,
            ),
            patch(
                "app.services.chat_runs.generate_session_title",
                return_value="API login JWT",
            ),
        ):
            client = TestClient(app)
            with client.stream(
                "POST",
                f"/api/v1/chat/sessions/{main.id}/messages",
                json={"content": "Viết giúp tôi một API login bằng JWT"},
            ) as resp:
                assert resp.status_code == 200
                body = "".join(resp.iter_text())
            assert "event: session_updated" in body
            assert "API login JWT" in body
    finally:
        app.dependency_overrides.clear()

    db.expire_all()
    db.refresh(main)
    assert main.title == "API login JWT"


def test_list_sessions_pagination(db: Session, user: User) -> None:
    for i in range(5):
        chat_svc.create_main_session(db, user.id, title=f"s{i}")
    db.commit()

    page1, more1 = chat_svc.list_main_sessions_page(db, user.id, limit=2, offset=0)
    assert more1 is True
    assert len(page1) == 2

    page2, more2 = chat_svc.list_main_sessions_page(db, user.id, limit=2, offset=2)
    assert more2 is True
    assert len(page2) == 2
    assert {s.id for s in page1}.isdisjoint({s.id for s in page2})

    page3, more3 = chat_svc.list_main_sessions_page(db, user.id, limit=2, offset=4)
    assert more3 is False
    assert len(page3) == 1


def test_pin_session_limit_three(db: Session, user: User) -> None:
    s1 = chat_svc.create_main_session(db, user.id, title="p1")
    s2 = chat_svc.create_main_session(db, user.id, title="p2")
    s3 = chat_svc.create_main_session(db, user.id, title="p3")
    s4 = chat_svc.create_main_session(db, user.id, title="p4")
    db.commit()

    chat_svc.pin_session(db, user.id, s1.id)
    chat_svc.pin_session(db, user.id, s2.id)
    chat_svc.pin_session(db, user.id, s3.id)
    db.commit()

    with pytest.raises(ConflictError):
        chat_svc.pin_session(db, user.id, s4.id)

    # idempotent pin
    again = chat_svc.pin_session(db, user.id, s1.id)
    assert again.is_pinned is True

    chat_svc.unpin_session(db, user.id, s2.id)
    db.commit()
    pinned = chat_svc.pin_session(db, user.id, s4.id)
    db.commit()
    assert pinned.is_pinned is True
    assert pinned.pinned_at is not None

    listed = chat_svc.list_main_sessions(db, user.id)
    assert listed[0].is_pinned is True
    assert listed[1].is_pinned is True
    assert listed[2].is_pinned is True
    pinned_ids = {s.id for s in listed if s.is_pinned}
    assert pinned_ids == {s1.id, s3.id, s4.id}


def test_pin_subsession_shares_limit(db: Session, user: User) -> None:
    main = chat_svc.create_main_session(db, user.id, title="m")
    m1 = messages_svc.add_message(db, main, role="user", content="hi")
    db.commit()
    sub = chat_svc.fork_subsession(db, user.id, main.id, forked_from_message_id=m1.id)
    db.commit()

    chat_svc.pin_session(db, user.id, main.id)
    chat_svc.pin_session(db, user.id, sub.id)
    db.commit()
    assert sub.is_pinned is True

    s2 = chat_svc.create_main_session(db, user.id, title="m2")
    s3 = chat_svc.create_main_session(db, user.id, title="m3")
    db.commit()
    chat_svc.pin_session(db, user.id, s2.id)
    db.commit()

    with pytest.raises(ConflictError):
        chat_svc.pin_session(db, user.id, s3.id)

    subs = chat_svc.list_subsessions(db, user.id, main.id)
    assert subs[0].id == sub.id
    assert subs[0].is_pinned is True

    chat_svc.unpin_session(db, user.id, sub.id)
    db.commit()
    pinned = chat_svc.pin_session(db, user.id, s3.id)
    db.commit()
    assert pinned.is_pinned is True


def test_last_message_at_tracks_main_and_sub(db: Session, user: User) -> None:
    main = chat_svc.create_main_session(db, user.id, title="lm")
    db.commit()
    assert main.last_message_at is None

    messages_svc.add_message(db, main, role="user", content="on main")
    db.commit()
    db.refresh(main)
    assert main.last_message_at is not None

    m1 = messages_svc.add_message(db, main, role="assistant", content="ok")
    db.commit()
    db.refresh(main)
    main_ts = main.last_message_at
    assert main_ts is not None

    sub = chat_svc.fork_subsession(db, user.id, main.id, forked_from_message_id=m1.id)
    db.commit()
    db.refresh(main)
    # Fork alone không đổi last_message_at của main.
    assert main.last_message_at == main_ts

    messages_svc.add_message(db, sub, role="user", content="on sub")
    db.commit()
    db.refresh(main)
    db.refresh(sub)
    assert sub.last_message_at is not None
    assert main.last_message_at is not None
    assert main.last_message_at >= sub.last_message_at
    assert main.last_message_at > main_ts


def test_mark_read_and_has_unread(db: Session, user: User) -> None:
    main = chat_svc.create_main_session(db, user.id, title="read")
    db.commit()
    assert chat_svc.session_has_unread(db, main) is False

    messages_svc.add_message(db, main, role="user", content="q")
    messages_svc.add_message(db, main, role="assistant", content="a")
    db.commit()
    db.refresh(main)
    assert chat_svc.session_has_unread(db, main) is True

    chat_svc.mark_session_read(db, user.id, main.id)
    db.commit()
    db.refresh(main)
    assert chat_svc.session_has_unread(db, main) is False

    from app.api.deps import get_current_user
    from app.db.session import get_db

    def override_user():
        return user

    def override_db():
        yield db

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_db] = override_db
    try:
        client = TestClient(app)
        resp = client.post(f"/api/v1/chat/sessions/{main.id}/read")
        assert resp.status_code == 200
        body = resp.json()
        assert body["has_unread"] is False
        assert body["run_status"] in {"idle", "completed", "error", "running"}
        assert "last_read_at" in body
    finally:
        app.dependency_overrides.clear()


def test_concurrent_run_returns_409(db: Session, user: User, monkeypatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter")
    from datetime import UTC, datetime, timedelta

    from app.db.models import ChatRunRecord

    main = chat_svc.create_main_session(db, user.id, title="busy")
    run_id = uuid.uuid4()
    main.run_status = "running"
    main.active_run_id = run_id
    db.commit()

    message = messages_svc.add_message(db, main, role="user", content="first")
    db.add(
        ChatRunRecord(
            id=run_id,
            session_id=main.id,
            user_id=user.id,
            user_message_id=message.id,
            owner=uuid.uuid4(),
            status="running",
            lease_until=datetime.now(UTC) + timedelta(seconds=30),
        )
    )
    db.commit()

    from app.api.deps import get_current_user
    from app.db.session import get_db

    def override_user():
        return user

    def override_db():
        yield db

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_db] = override_db
    try:
        client = TestClient(app)
        resp = client.post(
            f"/api/v1/chat/sessions/{main.id}/messages",
            json={"content": "second"},
        )
        assert resp.status_code == 409
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def chat_client(db: Session, user: User):
    from app.api.deps import get_current_user
    from app.db.session import get_db

    def override_db():
        yield db

    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = override_db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def _run_started(response):
    assert response.status_code == 200, response.text
    for item in response.text.strip().split("\n\n"):
        if item.startswith("id:") or item.startswith("event:"):
            fields = dict(line.split(": ", 1) for line in item.splitlines())
            if fields.get("event") == "run_started":
                return json.loads(fields["data"])
    pytest.fail("SSE thiếu run_started")


@pytest.mark.parametrize("has_key", [True, False])
def test_model_credentials_gate_chat_before_writes(
    db: Session, user: User, chat_client, monkeypatch, has_key: bool
):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter" if has_key else "")
    main = chat_svc.create_main_session(db, user.id, title="models")
    db.commit()

    models = chat_client.get("/api/v1/models")
    assert models.status_code == 200
    assert models.json()["default"] == "openrouter:openai/gpt-6-luna"
    assert {model["id"]: model["available"] for model in models.json()["items"]} == {
        "openrouter:openai/gpt-6-luna": has_key,
        "openrouter:anthropic/claude-haiku-5.5": has_key,
        "openrouter:nvidia/nemotron-3.5-super-vl:free": has_key,
        "openrouter:nvidia/nemotron-3.5-lightning:free": has_key,
    }
    assert "test-openrouter" not in models.text
    catalog = {model["id"]: model for model in models.json()["items"]}
    for model_id in (
        "openrouter:openai/gpt-6-luna",
        "openrouter:anthropic/claude-haiku-5.5",
    ):
        model = catalog[model_id]
        assert model["supported_efforts"] == ["low", "medium", "high", "xhigh", "max"]
        assert model["default_reasoning"] == {"effort": "medium"}
        assert not model["supports_reasoning_toggle"]
    for model_id in (
        "openrouter:nvidia/nemotron-3.5-super-vl:free",
        "openrouter:nvidia/nemotron-3.5-lightning:free",
    ):
        model = catalog[model_id]
        assert model["supported_efforts"] == []
        assert model["default_reasoning"] is None
        assert model["supports_reasoning_toggle"]
    assert all(not model["supports_reasoning_budget"] for model in catalog.values())
    assert all(
        model["suggested_reasoning_budget"] is None for model in catalog.values()
    )

    request = {"content": "hi"}
    if has_key:
        request["model"] = "openai:gpt-5.4-nano"
    with patch("app.api.v1.chat.chat_runs.start_chat_run") as start:
        response = chat_client.post(
            f"/api/v1/chat/sessions/{main.id}/messages", json=request
        )
    if has_key:
        assert response.status_code == 400
    else:
        assert response.status_code == 503
        assert response.json()["detail"]["code"] == "model_unavailable"
    start.assert_not_called()
    assert chat_svc.list_session_messages(db, main) == []


def test_reasoning_validates_persists_and_regenerates(
    db, user, chat_client, monkeypatch
):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter")
    main = chat_svc.create_main_session(db, user.id, title="reasoning")
    db.commit()
    url = f"/api/v1/chat/sessions/{main.id}"
    calls = []

    async def fake_events(**kwargs):
        reasoning = kwargs["reasoning"]
        calls.append((kwargs["model"], reasoning.model_dump() if reasoning else None))
        yield {"event": "message_completed", "data": {"content": "Hello"}}

    luna = "openrouter:openai/gpt-6-luna"
    haiku = "openrouter:anthropic/claude-haiku-5.5"
    with patch("app.services.chat_runs.iter_agent_events", new=fake_events):
        invalid = chat_client.post(
            f"{url}/messages",
            json={
                "content": "Hi",
                "model": luna,
                "reasoning": {"effort": "none"},
            },
        )
        assert invalid.status_code == 400
        assert invalid.json()["detail"]["code"] == "unsupported_reasoning"
        assert chat_svc.list_session_messages(db, main) == []
        assert chat_client.get(url).json()["last_used"] is None

        response = chat_client.post(
            f"{url}/messages",
            json={"content": "Hi", "model": luna, "reasoning": {"effort": "high"}},
        )
        assert "event: message_completed" in response.text
        first = _run_started(response)["last_used"]
        assert first["model"] == luna
        assert first["reasoning"] == {"effort": "high"}
        assert datetime.fromisoformat(first["used_at"]).utcoffset().total_seconds() == 0
        assert chat_client.get(url).json()["last_used"] == first
        messages = chat_svc.list_session_messages(db, main)
        assert [message.metadata_["reasoning"] for message in messages] == [
            {"effort": "high"},
            {"effort": "high"},
        ]

        for overrides in ({}, {"reasoning": None}, {"model": haiku}):
            response = chat_client.post(
                f"{url}/regenerate",
                json={"user_message_id": str(messages[0].id), **overrides},
            )
            assert "event: message_completed" in response.text

    latest = _run_started(response)["last_used"]
    assert latest["model"] == haiku
    assert latest["reasoning"] == {"effort": "medium"}
    assert datetime.fromisoformat(latest["used_at"]) >= datetime.fromisoformat(
        first["used_at"]
    )
    assert chat_client.get(url).json()["last_used"] == latest
    items = chat_client.get("/api/v1/chat/sessions").json()["items"]
    assert (
        next(item for item in items if item["id"] == str(main.id))["last_used"]
        == latest
    )
    hits = chat_client.get("/api/v1/chat/sessions/search", params={"q": "reasoning"})
    assert hits.json()["items"][0]["session"]["last_used"] == latest
    assert db.get(Message, messages[0].id).metadata_["reasoning"] == {"effort": "high"}

    fork = chat_client.post(
        f"{url}/fork", json={"forked_from_message_id": str(messages[1].id)}
    )
    assert fork.status_code == 201, fork.text
    child = fork.json()
    assert child["last_used"] is None
    nemotron = "openrouter:nvidia/nemotron-3.5-super-vl:free"
    with (
        patch("app.services.chat_runs.iter_agent_events", new=fake_events),
        patch("app.services.chat_runs.generate_session_title", return_value="Child"),
    ):
        reply = chat_client.post(
            f"/api/v1/chat/sessions/{child['id']}/messages",
            json={"content": "Subsession", "model": nemotron},
        )
    child_used = _run_started(reply)["last_used"]
    assert child_used["model"] == nemotron
    assert child_used["reasoning"] is None
    assert chat_client.get(f"{url}/subsessions").json()[0]["last_used"] == child_used
    assert chat_client.get(url).json()["last_used"] == latest

    assert calls == [
        (luna, {"effort": "high"}),
        (luna, {"effort": "high"}),
        (luna, {"effort": "medium"}),
        (haiku, {"effort": "medium"}),
        (nemotron, None),
    ]


@pytest.mark.parametrize("mode", ["empty", "partial_error"])
def test_sse_failed_answers_are_closed_and_not_persisted(
    db: Session, user: User, chat_client, monkeypatch, mode: str
):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter")
    main = chat_svc.create_main_session(db, user.id, title="errors")
    db.commit()
    closed = False

    async def fake_events(**kwargs):
        nonlocal closed
        assert kwargs["model"] == "openrouter:openai/gpt-6-luna"
        try:
            if mode == "empty":
                yield {"event": "message_completed", "data": {"content": "  "}}
            else:
                yield {"event": "message_delta", "data": {"delta": "partial"}}
                yield {
                    "event": "error",
                    "data": {
                        "code": "model_provider_error",
                        "detail": "test public detail",
                    },
                }
        finally:
            closed = True

    with patch("app.services.chat_runs.iter_agent_events", new=fake_events):
        response = chat_client.post(
            f"/api/v1/chat/sessions/{main.id}/messages",
            json={"content": "hello", "model": "openrouter:openai/gpt-6-luna"},
        )
    assert response.status_code == 200
    assert "event: error" in response.text
    code = "empty_answer" if mode == "empty" else "model_provider_error"
    assert code in response.text
    assert "event: message_completed" not in response.text
    assert '"status": "error"' in response.text
    assert closed
    db.refresh(main)
    assert main.run_status == "error"
    assert main.last_used == _run_started(response)["last_used"]
    assert [msg.role for msg in chat_svc.list_session_messages(db, main)] == ["user"]


def test_regenerate_missing_inherited_model_key_does_not_mark_read(
    db: Session, user: User, chat_client, monkeypatch
):
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    main = chat_svc.create_main_session(db, user.id, title="history")
    message = messages_svc.add_message(
        db,
        main,
        role="user",
        content="Hello",
        metadata={"model": "openrouter:openai/gpt-6-luna"},
    )
    db.commit()
    before_read_at = main.last_read_at

    with patch("app.api.v1.chat.chat_runs.start_chat_run") as start:
        response = chat_client.post(
            f"/api/v1/chat/sessions/{main.id}/regenerate",
            json={"user_message_id": str(message.id)},
        )
    assert response.status_code == 503
    start.assert_not_called()
    db.refresh(main)
    assert main.last_read_at == before_read_at


def test_regenerate_removed_model_uses_default(db, user, chat_client, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter")
    main = chat_svc.create_main_session(db, user.id, title="history")
    message = messages_svc.add_message(
        db,
        main,
        role="user",
        content="Hello",
        metadata={
            "model": "openrouter:baidu/ernie-5.5-flash-preview:free",
            "reasoning": {"effort": "high"},
        },
    )
    db.commit()

    async def fake_events(**kwargs):
        assert kwargs["model"] == "openrouter:openai/gpt-6-luna"
        assert kwargs["reasoning"].model_dump() == {"effort": "medium"}
        yield {"event": "message_completed", "data": {"content": "Hello again"}}

    with patch("app.services.chat_runs.iter_agent_events", new=fake_events):
        response = chat_client.post(
            f"/api/v1/chat/sessions/{main.id}/regenerate",
            json={"user_message_id": str(message.id)},
        )

    assert response.status_code == 200
    assert "event: message_completed" in response.text
    assert chat_svc.list_session_messages(db, main)[-1].metadata_["model"] == (
        "openrouter:openai/gpt-6-luna"
    )


def test_context_ack_replay_and_regenerate_privacy(chat_client, monkeypatch):
    import json

    from app.schemas.chat_context import NormalizedLocation

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter")
    monkeypatch.setattr(
        "app.services.chat_context.browser_city",
        lambda point: NormalizedLocation(
            source="browser", city="Đà Nẵng" if point.latitude < 18 else "Hà Nội"
        ),
    )
    observed = []

    async def fake_events(**kwargs):
        observed.append(kwargs["turn_context"])
        yield {"event": "message_completed", "data": {"content": "hello"}}

    def started(response):
        assert response.status_code == 200, response.text
        for item in response.text.strip().split("\n\n"):
            fields = dict(line.split(": ", 1) for line in item.splitlines())
            if fields.get("event") == "run_started":
                return json.loads(fields["data"])
        pytest.fail("SSE thiếu run_started")

    root = "/api/v1/chat"
    original = {
        "update_id": "original",
        "timezone": "Asia/Ho_Chi_Minh",
        "location": {
            "source": "browser",
            "latitude": 16.05,
            "longitude": 108.2,
            "accuracy_m": 20,
        },
    }

    def payload(update=None, **fields):
        return {
            "browser_context_id": "one-browser",
            **fields,
            **({"context_update": update} if update else {}),
        }

    response = chat_client.post(root + "/sessions", json=payload(original, title="ctx"))
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["context_ack"]["update_id"] == "original"
    retry_create = chat_client.post(
        root + "/sessions", json=payload(original, title="ctx")
    )
    assert retry_create.json()["id"] == created["id"]
    assert retry_create.json()["context_ack"] == created["context_ack"]
    base = f"{root}/sessions/{created['id']}"

    with patch("app.services.chat_runs.iter_agent_events", new=fake_events):
        first = started(
            chat_client.post(base + "/messages", json=payload(content="hi"))
        )
        assert "context_ack" not in first
        assert first["chat_context"]["location"]["city"] == "Đà Nẵng"
        second = started(
            chat_client.post(
                base + "/messages",
                json=payload(
                    {"update_id": "second", "timezone": "UTC"}, content="second"
                ),
            )
        )
        assert second["context_ack"]["location"]["city"] == "Đà Nẵng"
        movement = started(
            chat_client.post(
                base + "/messages",
                json=payload(
                    {
                        "update_id": "move",
                        "location": {
                            "source": "browser",
                            "latitude": 21.03,
                            "longitude": 105.85,
                            "accuracy_m": 20,
                        },
                    },
                    content="moved",
                ),
            )
        )
        assert movement["context_ack"]["location"]["city"] == "Hà Nội"
        other_browser = started(
            chat_client.post(
                base + "/messages",
                json={
                    "browser_context_id": "other-browser",
                    "content": "another device",
                },
            )
        )
        assert other_browser["chat_context"]["location"] is None
        assert other_browser["browser_context_id"] == "other-browser"
        branch = started(
            chat_client.post(
                base + "/ask-from-selection",
                json=payload(
                    {"update_id": "branch", "timezone": None},
                    message_id=first["user_message_id"],
                    target="subsession",
                    selected_text="hi",
                    question="expand",
                ),
            )
        )
        assert branch["session_id"] != created["id"]
        assert branch["context_ack"]["update_id"] == "branch"
        assert branch["chat_context"]["timezone"] is None
        assert branch["chat_context"]["location"]["city"] == "Hà Nội"
        branch_url = (
            f"{root}/sessions/{branch['session_id']}/runs/{branch['run_id']}/stream"
        )
        replay = started(chat_client.get(branch_url))
        assert replay == branch
        stale = started(
            chat_client.post(
                base + "/messages", json=payload(original, content="retry")
            )
        )
        assert stale["context_ack"]["timezone"] == "UTC"
        legacy = started(
            chat_client.post(
                base + "/messages",
                json=payload(
                    {
                        "update_id": "legacy",
                        "location": {"source": "manual", "city": "Hà Nội"},
                    },
                    content="older UI",
                ),
            )
        )
        assert legacy["context_ack"]["location"] is None
        assert chat_client.patch(
            root + "/context-preferences", json={"location_enabled": False}
        ).json() == {"location_enabled": False}
        replay_after_opt_out = started(chat_client.get(branch_url))
        assert replay_after_opt_out["chat_context"]["location"] is None
        assert replay_after_opt_out["context_ack"]["location"] is None
        regenerated = started(
            chat_client.post(
                base + "/regenerate",
                json=payload(user_message_id=first["user_message_id"]),
            )
        )
    assert observed[-1].now_at == observed[0].now_at
    assert regenerated["chat_context"] == {
        "timezone": "Asia/Ho_Chi_Minh",
        "location_enabled": False,
        "location": None,
    }
    assert observed[-1].location is None


def test_sse_resume_and_expired_run_retention(db, user, chat_client, monkeypatch):
    import subprocess
    import sys
    from datetime import timedelta

    from app.db.models import ChatRunRecord
    from app.services import chat_run_store as store

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter")
    session = chat_svc.create_main_session(db, user.id, title="resume")
    db.commit()
    url = f"/api/v1/chat/sessions/{session.id}"
    with patch("app.services.chat_runs.iter_agent_events", new=_fake_agent_events):
        response = chat_client.post(f"{url}/messages", json={"content": "test replay"})
    assert response.status_code == 200
    events = response.text.strip().split("\n\n")
    cursors = [int(event.splitlines()[0].removeprefix("id: ")) for event in events]
    assert cursors == list(range(1, len(events) + 1))
    run = db.scalar(select(ChatRunRecord).where(ChatRunRecord.session_id == session.id))
    stream_url = f"{url}/runs/{run.id}/stream"
    replay = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
from uuid import UUID

from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.db.models import User
from app.db.session import SessionLocal
from app.main import app

user_id, url, cursor = sys.argv[1:]
with SessionLocal() as db:
    user = db.get(User, UUID(user_id))
app.dependency_overrides[get_current_user] = lambda: user
response = TestClient(app).get(url, headers={"Last-Event-ID": cursor})
response.raise_for_status()
print(response.text, end="")
""",
            str(user.id),
            stream_url,
            str(cursors[1]),
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert replay.stdout.strip().split("\n\n") == events[2:]
    assert (
        chat_client.get(stream_url, headers={"Last-Event-ID": "-1"}).status_code == 400
    )
    assert [m.role for m in chat_svc.list_session_messages(db, session)] == [
        "user",
        "assistant",
    ]

    run.finished_at = store.clock(db) - store.RETENTION - timedelta(seconds=1)
    db.commit()
    assert chat_client.get(stream_url).status_code == 404
    run_id = run.id
    store.maintain()
    db.expire_all()
    assert db.get(ChatRunRecord, run_id) is None
    assert (
        len(db.scalars(select(Message).where(Message.session_id == session.id)).all())
        == 2
    )


def test_worker_lease_expiry_closes_stream_and_fences_old_worker(db, user, chat_client):
    from datetime import timedelta

    from app.db.models import ChatRunRecord
    from app.services import chat_run_store as store

    session = chat_svc.create_main_session(db, user.id, title="expired")
    msg = messages_svc.add_message(db, session, role="user", content="interrupted")
    run_id, owner = uuid.uuid4(), uuid.uuid4()
    session.active_run_id = run_id
    session.run_status = "running"
    db.add(
        ChatRunRecord(
            id=run_id,
            session_id=session.id,
            user_id=user.id,
            user_message_id=msg.id,
            owner=owner,
            status="running",
            lease_until=store.clock(db) - timedelta(seconds=1),
        )
    )
    db.commit()

    with pytest.raises(store.LeaseLost):
        store.publish(run_id, owner, "message_delta", {"delta": "stale worker"})
    response = chat_client.get(
        f"/api/v1/chat/sessions/{session.id}/runs/{run_id}/stream"
    )
    assert response.status_code == 200
    assert "run_interrupted" in response.text
    assert response.text.count("event: done") == 1
    assert "stale worker" not in response.text
    db.refresh(session)
    assert session.run_status == "error"
    assert session.active_run_id is None
    assert [m.role for m in chat_svc.list_session_messages(db, session)] == ["user"]


def test_parallel_writers_reserve_only_one_run(db, user, monkeypatch):
    import asyncio
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from app.db.models import ChatRunRecord
    from app.services import chat_runs

    session = chat_svc.create_main_session(db, user.id, title="writers")
    db.commit()
    session_id, user_id = session.id, user.id
    ready = Barrier(2)

    def close_worker(coro):
        coro.close()

    monkeypatch.setattr(chat_runs, "_background", close_worker)

    def send(content):
        with Session(get_engine()) as worker_db:
            ready.wait(timeout=3)
            session = chat_runs.lock_chat_session(worker_db, user_id, session_id)
            try:
                chat_runs.ensure_session_idle(worker_db, session)
            except ConflictError:
                return None
            message = messages_svc.add_message(
                worker_db, session, role="user", content=content
            )
            return asyncio.run(
                chat_runs.start_chat_run(
                    worker_db,
                    session=session,
                    user_message_id=message.id,
                    model="openrouter:openai/gpt-6-luna",
                )
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(send, ["first", "second"]))

    runs = db.scalars(
        select(ChatRunRecord).where(ChatRunRecord.session_id == session_id)
    ).all()
    assert len(runs) == 1
    assert set(results) == {None, runs[0].id}
    assert len(chat_svc.list_session_messages(db, session)) == 1


def test_run_deadline_closes_stream_without_assistant(
    db, user, chat_client, monkeypatch
):
    import asyncio

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter")
    monkeypatch.setenv("AGENT_RUN_TIMEOUT", "1")
    session = chat_svc.create_main_session(db, user.id, title="slow provider")
    db.commit()
    closed = False

    async def slow_events(**_):
        nonlocal closed
        try:
            yield {"event": "message_delta", "data": {"delta": "partial"}}
            await asyncio.sleep(60)
        finally:
            closed = True

    with patch("app.services.chat_runs.iter_agent_events", new=slow_events):
        response = chat_client.post(
            f"/api/v1/chat/sessions/{session.id}/messages",
            json={"content": "test deadline"},
        )

    assert response.status_code == 200
    assert '"code": "run_timeout"' in response.text
    assert response.text.count("event: done") == 1
    assert closed
    assert [m.role for m in chat_svc.list_session_messages(db, session)] == ["user"]
