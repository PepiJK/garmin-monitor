"""Garmin Connect client adapter supporting interactive bootstrap and headless sync."""

import logging
import time
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

from garminconnect import (
    Garmin,
    GarminConnectAuthenticationError,
    GarminConnectConnectionError,
    GarminConnectTooManyRequestsError,
)

logger = logging.getLogger(__name__)

type JsonDict = dict[str, Any]
type MfaPromptFn = Callable[[], str]


class GarminClientError(RuntimeError):
    """Base error for Garmin Connect client operations."""


class GarminAuthError(GarminClientError):
    """Raised when Garmin authentication or token loading fails."""


class GarminRateLimitError(GarminClientError):
    """Raised when Garmin Connect enforces HTTP 429 / 427 rate limiting."""


class GarminClient:
    """Adapter around python-garminconnect with token persistence and backoff."""

    def __init__(
        self,
        token_dir: Path,
        *,
        max_retries: int = 3,
        base_backoff_sec: float = 1.0,
        sleep_fn: Callable[[float], None] = time.sleep,
        garmin_factory: Callable[..., Garmin] = Garmin,
    ) -> None:
        self.token_dir = token_dir
        self.max_retries = max_retries
        self.base_backoff_sec = base_backoff_sec
        self._sleep_fn = sleep_fn
        self._garmin_factory = garmin_factory
        self._api: Garmin | None = None

    @property
    def api(self) -> Garmin:
        """Return the authenticated Garmin API instance or raise GarminAuthError."""
        if self._api is None:
            raise GarminAuthError(
                "Garmin session is not initialized. Call load_session() or interactive_login()."
            )
        return self._api

    def interactive_login(
        self,
        email: str,
        password: str,
        prompt_mfa: MfaPromptFn | None = None,
    ) -> Path:
        """Authenticate interactively with credentials/MFA and persist tokens to token_dir."""
        if not email or not password:
            raise GarminAuthError("Both email and password are required for interactive login.")

        self.token_dir.mkdir(parents=True, exist_ok=True)
        mfa_callback: MfaPromptFn = prompt_mfa or (lambda: input("Enter Garmin MFA code: ").strip())
        client = self._garmin_factory(
            email=email,
            password=password,
            prompt_mfa=mfa_callback,
        )
        try:
            client.login(str(self.token_dir))
            if hasattr(client, "client") and hasattr(client.client, "dump"):
                client.client.dump(str(self.token_dir))
        except GarminConnectTooManyRequestsError as exc:
            raise GarminRateLimitError(str(exc)) from exc
        except (GarminConnectAuthenticationError, GarminConnectConnectionError) as exc:
            raise GarminAuthError(f"Interactive Garmin login failed: {exc}") from exc

        self._api = client
        return self.token_dir

    def load_session(self) -> None:
        """Load cached session tokens in headless mode without using raw credentials."""
        if not self.token_dir.exists() or not any(self.token_dir.iterdir()):
            raise GarminAuthError(
                f"Garmin token directory '{self.token_dir}' is missing or empty. "
                "Run 'python -m garmin_monitor auth login' first."
            )

        client = self._garmin_factory(email=None, password=None)
        try:
            client.login(str(self.token_dir))
            if hasattr(client, "client") and hasattr(client.client, "dump"):
                client.client.dump(str(self.token_dir))
        except GarminConnectTooManyRequestsError as exc:
            raise GarminRateLimitError(str(exc)) from exc
        except (
            GarminConnectAuthenticationError,
            GarminConnectConnectionError,
            FileNotFoundError,
        ) as exc:
            raise GarminAuthError(f"Failed to reload Garmin tokens: {exc}") from exc

        self._api = client

    def _call_with_backoff[T](self, fn: Callable[[], T], operation_name: str) -> T:
        """Execute a Garmin API call with exponential backoff on rate limits / transient errors."""
        last_error: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                return fn()
            except GarminConnectTooManyRequestsError as exc:
                last_error = exc
                if attempt >= self.max_retries:
                    raise GarminRateLimitError(
                        f"Rate limit exceeded during {operation_name}: {exc}"
                    ) from exc
                wait_sec = self.base_backoff_sec * (2 ** (attempt - 1))
                logger.warning(
                    f"Rate limited during {operation_name} (attempt {attempt}/{self.max_retries}); "
                    f"backing off {wait_sec:.1f}s"
                )
                self._sleep_fn(wait_sec)
            except GarminConnectAuthenticationError as exc:
                raise GarminAuthError(
                    f"Authentication error during {operation_name}: {exc}"
                ) from exc
            except GarminConnectConnectionError as exc:
                last_error = exc
                if attempt >= self.max_retries:
                    raise GarminClientError(
                        f"Connection error during {operation_name}: {exc}"
                    ) from exc
                wait_sec = self.base_backoff_sec * (2 ** (attempt - 1))
                self._sleep_fn(wait_sec)

        raise GarminClientError(f"Operation {operation_name} failed: {last_error}")

    def fetch_activities_by_date(self, start_date: date, end_date: date) -> list[JsonDict]:
        """Fetch activities between start_date and end_date (inclusive)."""
        start_str = start_date.isoformat()
        end_str = end_date.isoformat()
        result = self._call_with_backoff(
            lambda: self.api.get_activities_by_date(start_str, end_str),
            f"get_activities_by_date({start_str}, {end_str})",
        )
        return list(result) if isinstance(result, list) else []

    def fetch_activity_detail(self, activity_id: int | str) -> JsonDict | None:
        """Fetch detailed activity payload (including directWorkoutRpe and directWorkoutFeel)."""
        if not hasattr(self.api, "get_activity"):
            return None
        try:
            res = self._call_with_backoff(
                lambda: self.api.get_activity(activity_id),
                f"get_activity({activity_id})",
            )
            return dict(res) if isinstance(res, dict) else None
        except Exception as exc:
            logger.debug(f"Activity detail {activity_id} unavailable: {exc}")
            return None

    def _safe_fetch_dict(self, fn: Callable[[], Any], metric_name: str) -> Any:
        """Fetch an optional daily wellness endpoint, returning None if unavailable for a day."""
        try:
            return self._call_with_backoff(fn, metric_name)
        except Exception as exc:
            logger.debug(f"Metric {metric_name} unavailable: {exc}")
            return None

    def fetch_daily_health_bundle(self, target_date: date) -> JsonDict:
        """Fetch the complete daily physiological recovery bundle for target_date."""
        day_str = target_date.isoformat()
        bundle: JsonDict = {
            "date": day_str,
            "user_summary": self._safe_fetch_dict(
                lambda: self.api.get_user_summary(day_str), f"user_summary({day_str})"
            ),
            "sleep": self._safe_fetch_dict(
                lambda: self.api.get_sleep_data(day_str), f"sleep({day_str})"
            ),
            "hrv": self._safe_fetch_dict(lambda: self.api.get_hrv_data(day_str), f"hrv({day_str})"),
            "heart_rates": self._safe_fetch_dict(
                lambda: self.api.get_heart_rates(day_str), f"heart_rates({day_str})"
            ),
            "stress": self._safe_fetch_dict(
                lambda: self.api.get_stress_data(day_str), f"stress({day_str})"
            ),
            "body_battery": self._safe_fetch_dict(
                lambda: self.api.get_body_battery(day_str, day_str), f"body_battery({day_str})"
            ),
            "spo2": self._safe_fetch_dict(
                lambda: self.api.get_spo2_data(day_str), f"spo2({day_str})"
            ),
            "respiration": self._safe_fetch_dict(
                lambda: self.api.get_respiration_data(day_str), f"respiration({day_str})"
            ),
            "training_readiness": self._safe_fetch_dict(
                lambda: self.api.get_training_readiness(day_str), f"training_readiness({day_str})"
            ),
        }
        if hasattr(self.api, "get_max_metrics"):
            bundle["max_metrics"] = self._safe_fetch_dict(
                lambda: self.api.get_max_metrics(day_str), f"max_metrics({day_str})"
            )
        if hasattr(self.api, "get_race_predictions"):
            bundle["race_predictions"] = self._safe_fetch_dict(
                lambda: self.api.get_race_predictions(day_str, day_str, "daily"),
                f"race_predictions({day_str})",
            )
        if hasattr(self.api, "get_training_status"):
            bundle["training_status"] = self._safe_fetch_dict(
                lambda: self.api.get_training_status(day_str), f"training_status({day_str})"
            )
        return bundle

    def upload_workout(self, workout_payload: JsonDict) -> JsonDict:
        """Upload a structured workout template to Garmin Connect."""
        result = self._call_with_backoff(
            lambda: self.api.upload_workout(workout_payload),
            "upload_workout",
        )
        return dict(result) if isinstance(result, dict) else {}

    def schedule_workout(self, workout_id: int | str, date_str: str) -> JsonDict:
        """Schedule an uploaded workout ID onto a specific calendar date (YYYY-MM-DD)."""
        result = self._call_with_backoff(
            lambda: self.api.schedule_workout(workout_id, date_str),
            f"schedule_workout({workout_id}, {date_str})",
        )
        return dict(result) if isinstance(result, dict) else {}

    def delete_workout(self, workout_id: int | str) -> None:
        """Delete a workout template from Garmin Connect."""
        self._call_with_backoff(
            lambda: self.api.delete_workout(workout_id),
            f"delete_workout({workout_id})",
        )

    def unschedule_workout(self, schedule_id: int | str) -> None:
        """Remove a scheduled workout entry from the Garmin Connect calendar."""
        self._call_with_backoff(
            lambda: self.api.unschedule_workout(schedule_id),
            f"unschedule_workout({schedule_id})",
        )

    def send_scheduled_workouts_to_devices(self) -> None:
        """Trigger Garmin Connect to queue scheduled calendar workouts to user devices."""
        if not hasattr(self.api, "send_scheduled_workouts_to_devices"):
            return
        try:
            self._call_with_backoff(
                lambda: self.api.send_scheduled_workouts_to_devices(),
                "send_scheduled_workouts_to_devices",
            )
        except Exception as exc:
            logger.debug(f"Optional send_scheduled_workouts_to_devices call skipped: {exc}")

    def get_scheduled_workouts_by_period(
        self,
        start_date: str,
        end_date: str,
    ) -> list[JsonDict] | None:
        """Fetch scheduled calendar workouts between start_date and end_date (inclusive)."""
        if not hasattr(self.api, "get_scheduled_workouts_by_period"):
            return None
        try:
            res = self._call_with_backoff(
                lambda: self.api.get_scheduled_workouts_by_period(start_date, end_date),
                f"get_scheduled_workouts_by_period({start_date}, {end_date})",
            )
            return list(res) if isinstance(res, list) else None
        except Exception as exc:
            logger.debug(f"Optional get_scheduled_workouts_by_period call skipped: {exc}")
            return None

    def fetch_gear(self) -> list[JsonDict]:
        """Fetch user gear (shoes, etc.) and distance stats from Garmin Connect."""
        items: list[JsonDict] = []

        if hasattr(self.api, "get_gear_list"):
            try:
                res = self._call_with_backoff(
                    lambda: self.api.get_gear_list(start=0, limit=50),
                    "get_gear_list",
                )
                if isinstance(res, list):
                    items = [dict(item) for item in res if isinstance(item, dict)]
            except Exception as exc:
                logger.warning(f"Garmin v2 get_gear_list failed, trying legacy fallback: {exc}")

        if not items and hasattr(self.api, "get_gear"):
            try:
                profile = self._safe_fetch_dict(
                    lambda: self.api.get_user_profile(), "get_user_profile"
                )
                profile_pk = None
                if isinstance(profile, dict):
                    profile_pk = (
                        profile.get("userProfileNumber")
                        or profile.get("profileId")
                        or profile.get("id")
                    )
                if profile_pk is not None:
                    legacy = self._call_with_backoff(
                        lambda: self.api.get_gear(str(profile_pk)),
                        f"get_gear({profile_pk})",
                    )
                    if isinstance(legacy, list):
                        items = [dict(item) for item in legacy if isinstance(item, dict)]
            except Exception as exc:
                logger.warning(f"Garmin legacy get_gear failed: {exc}")

        if not items:
            return []

        if hasattr(self.api, "get_gear_stats"):
            for item in items:
                uuid = item.get("uuid")
                has_distance = (
                    item.get("totalDistance") is not None
                    or item.get("totalMeters") is not None
                    or item.get("currentUsageDistanceMeters") is not None
                )
                if uuid and not has_distance:
                    stats = self._safe_fetch_dict(
                        lambda u=str(uuid): self.api.get_gear_stats(u),
                        f"get_gear_stats({uuid})",
                    )
                    if isinstance(stats, dict) and stats:
                        item["stats"] = stats

        return items
