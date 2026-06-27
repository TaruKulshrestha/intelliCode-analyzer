import pytest

from tests.helpers import load_fixture


@pytest.mark.asyncio
async def test_analyze_persists_result(client, memory_db):
    code = load_fixture("python", "hardcoded_creds.py")
    response = await client.post(
        "/api/analyze",
        json={
            "code": code,
            "language": "python",
            "filename": "hardcoded_creds.py",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["filename"] == "hardcoded_creds.py"
    assert body["workspace_id"] == "default"
    assert body["total_issues"] >= 1
    assert len(memory_db.analyses.documents) == 1


@pytest.mark.asyncio
async def test_analyze_store_code_opt_in(client):
    code = "x = 1\n" * 600
    response = await client.post(
        "/api/analyze",
        json={
            "code": code,
            "language": "python",
            "filename": "long.py",
            "store_code": True,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["full_code"] == code
    assert len(body["code_snippet"]) == 500


@pytest.mark.asyncio
async def test_analyze_without_store_code_omits_full_code(client):
    code = "password = \"secret\"\n"
    response = await client.post(
        "/api/analyze",
        json={"code": code, "language": "python", "store_code": False},
    )
    assert response.status_code == 200
    assert response.json().get("full_code") is None


@pytest.mark.asyncio
async def test_history_lists_workspace_scoped_results(client, memory_db):
    code = load_fixture("python", "bare_except.py")
    await client.post(
        "/api/analyze",
        json={"code": code, "language": "python", "filename": "a.py"},
    )
    await client.post(
        "/api/analyze",
        json={"code": code, "language": "python", "filename": "b.py"},
    )

    response = await client.get("/api/history")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 2
    assert len(data["items"]) == 2
    assert all(not item.get("full_code") for item in data["items"])


@pytest.mark.asyncio
async def test_history_detail_includes_full_code_when_stored(client):
    code = "password = \"secret\"\n"
    create = await client.post(
        "/api/analyze",
        json={"code": code, "language": "python", "store_code": True},
    )
    analysis_id = create.json()["id"]

    detail = await client.get(f"/api/history/{analysis_id}")
    assert detail.status_code == 200
    assert detail.json()["full_code"] == code


@pytest.mark.asyncio
async def test_history_language_filter(client):
    py_code = load_fixture("python", "bare_except.py")
    js_code = load_fixture("javascript", "loose_equality.js")
    await client.post("/api/analyze", json={"code": py_code, "language": "python"})
    await client.post("/api/analyze", json={"code": js_code, "language": "javascript"})

    response = await client.get("/api/history", params={"language": "python"})
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert data["items"][0]["language"] == "python"


@pytest.mark.asyncio
async def test_analyze_requires_api_key(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "required-key")
    from importlib import reload
    import app.core.auth as auth_module
    import app.core.workspace as workspace_module

    reload(workspace_module)
    reload(auth_module)

    response = await client.post(
        "/api/analyze",
        json={"code": "x=1", "language": "python"},
        headers={},
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_workspace_isolation(workspace_client, memory_db):
    code = load_fixture("python", "bare_except.py")
    await workspace_client.post(
        "/api/analyze",
        json={"code": code, "language": "python", "filename": "scoped.py"},
    )

    assert len(memory_db.analyses.documents) == 1
    assert memory_db.analyses.documents[0]["workspace_id"] == "team-a"

    from httpx import ASGITransport, AsyncClient
    from app.main import app

    app.state.limiter.enabled = False
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        headers={"X-API-Key": "key-b"},
    ) as other_client:
        history = await other_client.get("/api/history")
        assert history.json()["total"] == 0

        analysis_id = memory_db.analyses.documents[0]["id"]
        detail = await other_client.get(f"/api/history/{analysis_id}")
        assert detail.status_code == 404


@pytest.mark.asyncio
async def test_suppression_audit_trail(client):
    code = load_fixture("python", "suppressed_bare_except.py")
    response = await client.post(
        "/api/analyze",
        json={"code": code, "language": "python"},
    )
    assert response.status_code == 200
    suppressions = response.json().get("suppressions_applied") or []
    assert len(suppressions) >= 1
    assert "bare-except" in suppressions[0]["rule_id"].lower()


@pytest.mark.asyncio
async def test_project_compare_by_id_endpoint(client, monkeypatch):
    baseline = {
        "id": "proj-base-id",
        "name": "demo",
        "source_type": "zip",
        "aggregate_health_score": 80,
        "total_issues": 1,
        "file_results": [
            {
                "id": "a1",
                "filename": "a.py",
                "filepath": "a.py",
                "language": "python",
                "code_snippet": "x=1",
                "bugs": [
                    {
                        "line": 1,
                        "severity": "low",
                        "category": "bug",
                        "message": "old issue",
                        "rule_id": "python:bare-except",
                    }
                ],
                "security_issues": [],
                "optimizations": [],
                "code_health_score": 80,
                "total_issues": 1,
            }
        ],
    }
    current = {
        "id": "proj-current-id",
        "name": "demo",
        "source_type": "zip",
        "aggregate_health_score": 70,
        "total_issues": 1,
        "file_results": [
            {
                "id": "a2",
                "filename": "a.py",
                "filepath": "a.py",
                "language": "python",
                "code_snippet": "x=2",
                "bugs": [
                    {
                        "line": 2,
                        "severity": "high",
                        "category": "security",
                        "message": "new issue",
                        "rule_id": "python:hardcoded-credentials",
                    }
                ],
                "security_issues": [],
                "optimizations": [],
                "code_health_score": 70,
                "total_issues": 1,
            }
        ],
    }

    class FakeCollection:
        async def find_one(self, query, projection=None):
            pid = query.get("id")
            if pid == "proj-base-id":
                return dict(baseline)
            if pid == "proj-current-id":
                return dict(current)
            return None

    class FakeDb:
        projects = FakeCollection()

    monkeypatch.setattr("app.routes.projects.get_db", lambda: FakeDb())

    response = await client.post(
        "/api/projects/compare-by-id",
        json={"baseline_id": "proj-base-id", "current_id": "proj-current-id"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["baseline_id"] == "proj-base-id"
    assert body["current_id"] == "proj-current-id"
    assert len(body["new_issues"]) == 1


@pytest.mark.asyncio
async def test_project_compare_endpoint(client):
    baseline = {
        "id": "proj-base",
        "name": "demo",
        "source_type": "zip",
        "aggregate_health_score": 80,
        "total_issues": 1,
        "file_results": [
            {
                "id": "a1",
                "filename": "a.py",
                "filepath": "a.py",
                "language": "python",
                "code_snippet": "x=1",
                "bugs": [
                    {
                        "line": 1,
                        "severity": "low",
                        "category": "bug",
                        "message": "old issue",
                        "rule_id": "python:bare-except",
                    }
                ],
                "security_issues": [],
                "optimizations": [],
                "code_health_score": 80,
                "total_issues": 1,
            }
        ],
    }
    current = {
        "id": "proj-current",
        "name": "demo",
        "source_type": "zip",
        "aggregate_health_score": 70,
        "total_issues": 1,
        "file_results": [
            {
                "id": "a2",
                "filename": "a.py",
                "filepath": "a.py",
                "language": "python",
                "code_snippet": "x=2",
                "bugs": [
                    {
                        "line": 2,
                        "severity": "high",
                        "category": "security",
                        "message": "new issue",
                        "rule_id": "python:hardcoded-credentials",
                    }
                ],
                "security_issues": [],
                "optimizations": [],
                "code_health_score": 70,
                "total_issues": 1,
            }
        ],
    }

    response = await client.post(
        "/api/projects/compare",
        json={"baseline": baseline, "current": current},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["baseline_id"] == "proj-base"
    assert body["current_id"] == "proj-current"
    assert len(body["new_issues"]) == 1
    assert len(body["resolved_issues"]) == 1
    assert body["file_deltas"][0]["filepath"] == "a.py"


@pytest.mark.asyncio
async def test_mark_false_positive_and_rescan(client, memory_db):
    code = load_fixture("python", "bare_except.py")
    first = await client.post(
        "/api/analyze",
        json={"code": code, "language": "python", "filename": "bare_except.py"},
    )
    assert first.status_code == 200
    body = first.json()
    assert body["total_issues"] >= 1
    issue = body["bugs"][0] if body["bugs"] else body["security_issues"][0]

    create = await client.post(
        "/api/suppressions",
        json={
            "rule_id": issue["rule_id"],
            "filename": "bare_except.py",
            "line": issue["line"],
            "reason": "false_positive",
        },
    )
    assert create.status_code == 200
    assert len(memory_db.suppressions.documents) == 1

    second = await client.post(
        "/api/analyze/preview",
        json={"code": code, "language": "python", "filename": "bare_except.py"},
    )
    assert second.status_code == 200
    rescan = second.json()
    matching = [
        i
        for i in [*rescan["bugs"], *rescan["security_issues"], *rescan["optimizations"]]
        if i.get("line") == issue["line"] and i.get("rule_id") == issue["rule_id"]
    ]
    assert matching == []
    stored_audit = [
        s for s in rescan.get("suppressions_applied") or [] if s.get("source") == "stored"
    ]
    assert len(stored_audit) >= 1


@pytest.mark.asyncio
async def test_suppression_analytics(client, memory_db):
    await client.post(
        "/api/suppressions",
        json={"rule_id": "intelliCode:bare-except", "reason": "false_positive"},
    )
    await client.post(
        "/api/suppressions",
        json={"rule_id": "intelliCode:bare-except", "filename": "a.py", "reason": "false_positive"},
    )
    await client.post(
        "/api/suppressions",
        json={"rule_id": "intelliCode:eval-usage", "reason": "wont_fix"},
    )

    response = await client.get("/api/suppressions/analytics")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 3
    assert len(data["top_rules"]) >= 2
    assert data["top_rules"][0]["count"] >= data["top_rules"][-1]["count"]


@pytest.mark.asyncio
async def test_delete_suppression(client, memory_db):
    created = await client.post(
        "/api/suppressions",
        json={"rule_id": "intelliCode:var-usage", "reason": "false_positive"},
    )
    suppression_id = created.json()["id"]

    deleted = await client.delete(f"/api/suppressions/{suppression_id}")
    assert deleted.status_code == 200
    assert len(memory_db.suppressions.documents) == 0
