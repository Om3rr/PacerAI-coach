"""Per-lap projection for `pacerai laps`."""
import json
from types import SimpleNamespace

from pacerai.cli import _slim_lap, cmd_laps, pace_min_per_km


class TestPaceMinPerKm:
    def test_matches_the_local_laps_script(self):
        # 1000m in 300s → 5:00; 400m in 80s → 3:20.
        assert pace_min_per_km(1000, 300) == "5:00"
        assert pace_min_per_km(400, 80) == "3:20"

    def test_rounds_seconds_per_km(self):
        assert pace_min_per_km(1000, 299.6) == "5:00"
        assert pace_min_per_km(1000, 299.4) == "4:59"

    def test_zero_or_missing_distance(self):
        assert pace_min_per_km(0, 60) is None
        assert pace_min_per_km(None, 60) is None
        assert pace_min_per_km(1000, None) is None


class TestSlimLap:
    def test_projects_the_coaching_fields(self):
        lap = {
            "lapIndex": 3,
            "intensityType": "INTERVAL",
            "wktStepIndex": 4,
            "distance": 1000.2,
            "duration": 300.4,
            "movingDuration": 290.2,
            "averageHR": 160,
            "maxHR": 172,
            "averageRunCadence": 178,
            "maxRunCadence": 186,
            "calories": 70.4,
            "elevationGain": 12.2,
            "elevationLoss": 3.4,
            "averagePower": 280,
            "normalizedPower": 290,
        }
        slim = _slim_lap(lap, 1)
        assert slim == {
            "lap": 3,
            "intensity_type": "INTERVAL",
            "step_index": 4,
            "distance_m": 1000,
            "duration_s": 300,
            "moving_duration_s": 290,
            "pace": "5:00",
            "avg_hr": 160,
            "max_hr": 172,
            "avg_cadence": 178,
            "max_cadence": 186,
            "calories": 70,
            "elevation_gain_m": 12,
            "elevation_loss_m": 3,
            "avg_power": 280,
            "normalized_power": 290,
        }

    def test_falls_back_to_enumerate_index_and_bike_cadence(self):
        slim = _slim_lap({
            "distance": 500,
            "duration": 90,
            "averageBikeCadence": 85,
            "maxBikeCadence": 110,
        }, 2)
        assert slim["lap"] == 2
        assert slim["intensity_type"] is None
        assert slim["step_index"] is None
        assert slim["avg_cadence"] == 85
        assert slim["max_cadence"] == 110
        assert slim["pace"] == "3:00"
        assert slim["avg_hr"] is None

    def test_rest_lap_with_no_distance_has_null_pace(self):
        slim = _slim_lap({
            "lapIndex": 1,
            "intensityType": "REST",
            "distance": 0,
            "duration": 60,
            "averageHR": 120,
            "maxHR": 125,
        }, 1)
        assert slim["pace"] is None
        assert slim["distance_m"] == 0
        assert slim["duration_s"] == 60
        assert slim["avg_hr"] == 120


class TestCmdLaps:
    def _run(self, monkeypatch, capsys, splits, full=False):
        class Client:
            def get_activity_splits(self, activity_id):
                assert activity_id == "999"
                return splits

        monkeypatch.setattr("pacerai.cli.get_garmin_client", lambda user: Client())
        cmd_laps(SimpleNamespace(user="omer", id="999", full=full))
        return json.loads(capsys.readouterr().out)

    def test_returns_projected_laps(self, monkeypatch, capsys):
        payload = self._run(monkeypatch, capsys, {
            "activityId": 999,
            "lapDTOs": [
                {
                    "lapIndex": 1,
                    "intensityType": "WARMUP",
                    "wktStepIndex": 0,
                    "distance": 1000,
                    "duration": 360,
                    "averageHR": 140,
                    "maxHR": 150,
                },
                {
                    "lapIndex": 2,
                    "intensityType": "ACTIVE",
                    "wktStepIndex": 1,
                    "distance": 1000,
                    "duration": 300,
                    "averageHR": 160,
                    "maxHR": 170,
                },
            ],
        })
        assert payload["status"] == "ok"
        assert [lap["lap"] for lap in payload["data"]] == [1, 2]
        assert payload["data"][0]["intensity_type"] == "WARMUP"
        assert payload["data"][0]["pace"] == "6:00"
        assert payload["data"][0]["avg_hr"] == 140
        assert payload["data"][0]["max_hr"] == 150
        assert payload["data"][1]["step_index"] == 1
        assert payload["data"][1]["pace"] == "5:00"

    def test_missing_lap_list_is_empty(self, monkeypatch, capsys):
        payload = self._run(monkeypatch, capsys, {"activityId": 999})
        assert payload["data"] == []

    def test_full_returns_the_raw_splits(self, monkeypatch, capsys):
        raw = {"lapDTOs": [{"lapIndex": 1, "distance": 100, "duration": 30}], "extra": True}
        payload = self._run(monkeypatch, capsys, raw, full=True)
        assert payload["data"] == raw
