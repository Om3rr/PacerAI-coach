"""Calendar month indexing for `pacerai scheduled`.

Garmin's /calendar-service/year/{y}/month/{m} uses 0-based months.
"""
import json
from datetime import date
from types import SimpleNamespace

from pacerai.cli import _calendar_service_paths, cmd_scheduled


class TestCalendarServicePaths:
    def test_january_is_month_zero(self):
        paths = _calendar_service_paths(date(2026, 1, 15), date(2026, 1, 15))
        assert paths == ["/calendar-service/year/2026/month/0"]

    def test_march_is_month_two(self):
        paths = _calendar_service_paths(date(2026, 3, 1), date(2026, 3, 31))
        assert paths == ["/calendar-service/year/2026/month/2"]

    def test_december_is_month_eleven(self):
        paths = _calendar_service_paths(date(2026, 12, 31), date(2026, 12, 31))
        assert paths == ["/calendar-service/year/2026/month/11"]

    def test_range_across_months(self):
        # Jan 31 through Mar 1 must include January, February, and March.
        paths = _calendar_service_paths(date(2026, 1, 31), date(2026, 3, 1))
        assert paths == [
            "/calendar-service/year/2026/month/0",
            "/calendar-service/year/2026/month/1",
            "/calendar-service/year/2026/month/2",
        ]

    def test_year_boundary_december_to_january(self):
        paths = _calendar_service_paths(date(2025, 12, 31), date(2026, 1, 1))
        assert paths == [
            "/calendar-service/year/2025/month/11",
            "/calendar-service/year/2026/month/0",
        ]

    def test_range_across_two_year_boundaries(self):
        paths = _calendar_service_paths(date(2024, 11, 1), date(2026, 2, 28))
        months = [int(path.rsplit("/", 1)[-1]) for path in paths]
        # Nov 2024, Dec 2024, all of 2025, Jan 2026, Feb 2026.
        assert len(paths) == 16
        assert paths[0] == "/calendar-service/year/2024/month/10"
        assert paths[1] == "/calendar-service/year/2024/month/11"
        assert "/calendar-service/year/2025/month/0" in paths
        assert "/calendar-service/year/2025/month/11" in paths
        assert paths[-1] == "/calendar-service/year/2026/month/1"
        assert all(0 <= month <= 11 for month in months)
        assert len(paths) == len(set(paths))


class TestCmdScheduled:
    def test_fetches_each_month_and_filters_the_date_range(self, monkeypatch, capsys):
        calls = []
        payloads = {
            "/calendar-service/year/2025/month/11": {
                "calendarItems": [
                    {
                        "itemType": "workout",
                        "id": 1,
                        "workoutId": 10,
                        "title": "In range",
                        "date": "2025-12-30",
                        "sportTypeKey": "running",
                    },
                    {
                        "itemType": "workout",
                        "id": 2,
                        "workoutId": 11,
                        "title": "Before start",
                        "date": "2025-12-01",
                        "sportTypeKey": "running",
                    },
                    {"itemType": "activity", "id": 3, "date": "2025-12-30"},
                ]
            },
            "/calendar-service/year/2026/month/0": {
                "calendarItems": [
                    {
                        "itemType": "workout",
                        "id": 4,
                        "workoutId": 12,
                        "title": "January",
                        "date": "2026-01-02",
                        "sportTypeKey": "cycling",
                    },
                    {
                        "itemType": "workout",
                        "id": 5,
                        "workoutId": 13,
                        "title": "After end",
                        "date": "2026-01-20",
                        "sportTypeKey": "running",
                    },
                ]
            },
        }

        class Client:
            def connectapi(self, path, **kwargs):
                calls.append(path)
                return payloads[path]

        monkeypatch.setattr("pacerai.cli.get_garmin_client", lambda user: Client())
        cmd_scheduled(SimpleNamespace(
            user="omer", start="2025-12-15", end="2026-01-10", full=False,
        ))
        data = json.loads(capsys.readouterr().out)["data"]
        assert calls == [
            "/calendar-service/year/2025/month/11",
            "/calendar-service/year/2026/month/0",
        ]
        assert [item["schedule_id"] for item in data] == [1, 4]
        assert data[0]["name"] == "In range"
        assert data[1]["sport"] == "cycling"

    def test_skips_a_month_that_errors_and_keeps_the_rest(self, monkeypatch, capsys):
        class Client:
            def connectapi(self, path, **kwargs):
                if path.endswith("/month/11"):
                    raise RuntimeError("no calendar")
                return {
                    "calendarItems": [{
                        "itemType": "workout",
                        "id": 9,
                        "workoutId": 90,
                        "title": "January",
                        "date": "2026-01-05",
                        "sportTypeKey": "running",
                    }]
                }

        monkeypatch.setattr("pacerai.cli.get_garmin_client", lambda user: Client())
        cmd_scheduled(SimpleNamespace(
            user="omer", start="2025-12-01", end="2026-01-31", full=True,
        ))
        data = json.loads(capsys.readouterr().out)["data"]
        assert len(data) == 1
        assert data[0]["id"] == 9
