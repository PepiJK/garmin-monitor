"""Unit and integration tests for Garmin gear (running shoe) sync and dashboard API."""

from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest

from garmin_monitor.config import Settings
from garmin_monitor.db import connect_db, init_db
from garmin_monitor.garmin_client import GarminClient
from garmin_monitor.main import create_app
from garmin_monitor.sync_service import SyncService, parse_gear, upsert_gear


class FakeGearGarminApi:
    """Fake python-garminconnect API exposing v2 or legacy gear endpoints."""

    def __init__(
        self,
        *,
        v2_items: list[dict[str, Any]] | None = None,
        v2_raises: bool = False,
        legacy_items: list[dict[str, Any]] | None = None,
        stats_by_uuid: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        self._v2_items = v2_items
        self._v2_raises = v2_raises
        self._legacy_items = legacy_items or []
        self._stats_by_uuid = stats_by_uuid or {}

    def login(self, token_dir: str) -> None:
        return None

    def get_gear_list(self, start: int = 0, limit: int = 50) -> list[dict[str, Any]]:
        if self._v2_raises:
            raise RuntimeError("v2 unavailable")
        return list(self._v2_items or [])

    def get_user_profile(self) -> dict[str, Any]:
        return {"userProfileNumber": 987654}

    def get_gear(self, user_profile_pk: str) -> list[dict[str, Any]]:
        return list(self._legacy_items)

    def get_gear_stats(self, uuid: str) -> dict[str, Any]:
        return dict(self._stats_by_uuid.get(uuid, {}))


class FakeSyncClient:
    """Minimal GarminClient stub for SyncService gear integration tests."""

    def __init__(self, gear_items: list[dict[str, Any]]) -> None:
        self._gear_items = gear_items

    def load_session(self) -> None:
        return None

    def fetch_activities_by_date(self, start_date: date, end_date: date) -> list[dict[str, Any]]:
        return []

    def fetch_daily_health_bundle(self, target_date: date) -> dict[str, Any]:
        return {"date": target_date.isoformat()}

    def fetch_gear(self) -> list[dict[str, Any]]:
        return list(self._gear_items)


def test_parse_gear_v2_payload() -> None:
    raw = {
        "uuid": "1111-2222-3333",
        "name": "ASICS Novablast 5",
        "brand": "ASICS",
        "model": "Novablast 5",
        "gearType": "SHOES",
        "status": "ACTIVE",
        "firstUseDate": "2025-08-12T00:00:00.0",
        "currentUsageDistanceMeters": 245300.0,
        "maxUsageDistanceMeters": 600000.0,
        "totalActivities": 32,
        "associatedActivityTypes": [{"activityTypeKey": "running"}],
    }
    rec = parse_gear(raw, synced_at="2026-12-12T20:00:00+00:00")
    assert rec.gear_uuid == "1111-2222-3333"
    assert rec.display_name == "ASICS Novablast 5"
    assert rec.gear_type == "shoes"
    assert rec.brand == "ASICS"
    assert rec.model == "Novablast 5"
    assert rec.status == "active"
    assert rec.date_begin == "2025-08-12"
    assert rec.total_distance_m == pytest.approx(245300.0)
    assert rec.max_distance_m == pytest.approx(600000.0)
    assert rec.total_activities == 32
    assert rec.is_default_running == 1


def test_parse_gear_legacy_payload_with_stats() -> None:
    raw = {
        "uuid": "abcdef123456",
        "gearMakeName": "Brooks",
        "gearModelName": "Ghost 16",
        "gearTypeName": "Shoes",
        "gearStatusName": "retired",
        "dateBegin": "2024-03-01",
        "dateEnd": "2025-07-01",
        "maximumMeters": 700000,
        "stats": {
            "totalDistance": 680500.0,
            "totalActivities": 84,
        },
    }
    rec = parse_gear(raw, synced_at="2026-12-12T20:00:00+00:00")
    assert rec.display_name == "Brooks Ghost 16"
    assert rec.status == "retired"
    assert rec.date_begin == "2024-03-01"
    assert rec.date_end == "2025-07-01"
    assert rec.total_distance_m == pytest.approx(680500.0)
    assert rec.max_distance_m == pytest.approx(700000.0)
    assert rec.total_activities == 84
    assert rec.is_default_running == 0


def test_garmin_client_fetch_gear_v2_with_stats_enrichment(tmp_path: Path) -> None:
    token_dir = tmp_path / "tokens"
    token_dir.mkdir()
    (token_dir / "oauth1_token.json").write_text("{}", encoding="utf-8")

    fake_api = FakeGearGarminApi(
        v2_items=[{"uuid": "shoe-1", "name": "Pegasus 41", "gearType": "SHOES"}],
        stats_by_uuid={"shoe-1": {"totalDistance": 123400.0, "totalActivities": 15}},
    )
    client = GarminClient(token_dir, garmin_factory=lambda **_: fake_api)
    client.load_session()

    items = client.fetch_gear()
    assert len(items) == 1
    assert items[0]["stats"]["totalDistance"] == 123400.0


def test_garmin_client_fetch_gear_legacy_fallback(tmp_path: Path) -> None:
    token_dir = tmp_path / "tokens"
    token_dir.mkdir()
    (token_dir / "oauth1_token.json").write_text("{}", encoding="utf-8")

    fake_api = FakeGearGarminApi(
        v2_raises=True,
        legacy_items=[{"uuid": "legacy-1", "displayName": "Saucony Triumph"}],
        stats_by_uuid={"legacy-1": {"totalDistance": 310000.0, "totalActivities": 40}},
    )
    client = GarminClient(token_dir, garmin_factory=lambda **_: fake_api)
    client.load_session()

    items = client.fetch_gear()
    assert len(items) == 1
    assert items[0]["uuid"] == "legacy-1"
    assert items[0]["stats"]["totalDistance"] == 310000.0


def test_sync_service_persists_gear_and_updates_distance(tmp_path: Path) -> None:
    settings = Settings(
        database_path=tmp_path / "garmin.db",
        garmin_token_dir=tmp_path / "tokens",
    )
    client = FakeSyncClient(
        gear_items=[
            {
                "uuid": "shoe-a",
                "name": "ASICS Novablast 5",
                "brand": "ASICS",
                "model": "Novablast 5",
                "gearType": "SHOES",
                "status": "ACTIVE",
                "currentUsageDistanceMeters": 210000.0,
                "maxUsageDistanceMeters": 600000.0,
                "totalActivities": 25,
                "associatedActivityTypes": ["running"],
            }
        ]
    )
    service = SyncService(settings, client=client, post_sync_hook=None)  # type: ignore[arg-type]
    result = service.sync(days=1, reference_date=date(2026, 12, 12))
    assert result.gear_synced == 1

    # Update mileage on second sync (idempotent upsert)
    client._gear_items[0]["currentUsageDistanceMeters"] = 217500.0
    client._gear_items[0]["totalActivities"] = 26
    result2 = service.sync(days=1, reference_date=date(2026, 12, 12))
    assert result2.gear_synced == 1

    with connect_db(settings.database_path) as conn:
        rows = conn.execute("SELECT * FROM gear").fetchall()
    assert len(rows) == 1
    assert rows[0]["total_distance_m"] == pytest.approx(217500.0)
    assert rows[0]["total_activities"] == 26


@pytest.mark.asyncio
async def test_training_dashboard_returns_sorted_gear_items(tmp_path: Path) -> None:
    db_path = tmp_path / "garmin.db"
    init_db(db_path)
    with connect_db(db_path) as conn:
        upsert_gear(
            conn,
            parse_gear(
                {
                    "uuid": "shoe-retired",
                    "name": "Old Shoe",
                    "gearType": "SHOES",
                    "status": "RETIRED",
                    "currentUsageDistanceMeters": 650000.0,
                    "maxUsageDistanceMeters": 600000.0,
                    "totalActivities": 70,
                }
            ),
        )
        upsert_gear(
            conn,
            parse_gear(
                {
                    "uuid": "shoe-active",
                    "name": "ASICS Novablast 5",
                    "brand": "ASICS",
                    "model": "Novablast 5",
                    "gearType": "SHOES",
                    "status": "ACTIVE",
                    "firstUseDate": "2025-09-01",
                    "currentUsageDistanceMeters": 240000.0,
                    "maxUsageDistanceMeters": 600000.0,
                    "totalActivities": 30,
                    "associatedActivityTypes": ["running"],
                }
            ),
        )

    settings = Settings(database_path=db_path, garmin_token_dir=tmp_path / "tokens")
    app = create_app(settings=settings)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/api/training/dashboard?days=30")
    assert resp.status_code == 200
    payload = resp.json()
    assert len(payload["gear"]) == 2
    first = payload["gear"][0]
    assert first["gear_uuid"] == "shoe-active"
    assert first["total_distance_km"] == pytest.approx(240.0)
    assert first["max_distance_km"] == pytest.approx(600.0)
    assert first["usage_pct"] == pytest.approx(40.0)
    assert first["remaining_km"] == pytest.approx(360.0)
    assert first["is_default_running"] is True
    assert payload["gear"][1]["status"] == "retired"
