"""Unit tests for the two-tier AlertDispatcher."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.alert_dispatcher import AlertDispatcher


def _mock_db():
    db = MagicMock()
    db.add = MagicMock()
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    return db


class TestAlertDispatcher:
    @pytest.mark.asyncio
    async def test_critical_events_dispatch_immediately(self):
        dispatcher = AlertDispatcher(sns_topic_arn=None)
        db = _mock_db()

        res = await dispatcher.process_event(
            {
                "event_type": "landslide",
                "severity": "CRITICAL",
                "message": "NH-7 blocked near Chamoli",
                "source": "test",
            },
            db=db,
        )

        assert res["tier"] == "CRITICAL"
        assert res["dispatched"] is True
        assert dispatcher.get_buffered_count() == 0
        db.add.assert_called_once()
        db.flush.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_informational_events_buffer_until_summary(self):
        dispatcher = AlertDispatcher(sns_topic_arn=None)
        db = _mock_db()

        res = await dispatcher.process_event(
            {
                "event_type": "road_damage",
                "severity": "MODERATE",
                "message": "Minor pothole near Jorhat",
                "source": "test",
            },
            db=db,
        )

        assert res["tier"] == "INFORMATIONAL"
        assert res["dispatched"] is False
        assert dispatcher.get_buffered_count() == 1

        summary = await dispatcher.dispatch_batched_summary(db=db)
        assert summary["dispatched"] is True
        assert summary["count"] == 1
        assert dispatcher.get_buffered_count() == 0

    @pytest.mark.asyncio
    async def test_empty_summary_returns_no_events(self):
        dispatcher = AlertDispatcher(sns_topic_arn=None)
        res = await dispatcher.dispatch_batched_summary(db=_mock_db())
        assert res == {"dispatched": False, "count": 0, "reason": "no_events"}

    @pytest.mark.asyncio
    async def test_in_memory_log_respects_max_entries_cap(self):
        dispatcher = AlertDispatcher(sns_topic_arn=None, max_log_entries=3)
        db = _mock_db()

        for i in range(5):
            await dispatcher.process_event(
                {
                    "event_type": "landslide",
                    "severity": "CRITICAL",
                    "message": f"Event {i}",
                    "source": "test",
                },
                db=db,
            )

        recent = dispatcher.get_recent_alerts(10)
        assert len(recent) == 3
        assert [r["message"] for r in recent] == ["Event 4", "Event 3", "Event 2"]
