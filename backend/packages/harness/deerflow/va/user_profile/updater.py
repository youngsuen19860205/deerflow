"""UserProfileUpdater: load, save, and update the persistent user profile."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Default profile storage path (relative to the home directory)
_DEFAULT_PROFILE_DIR = Path.home() / ".deer-flow"
_DEFAULT_PROFILE_FILE = _DEFAULT_PROFILE_DIR / "user_profile.json"


def create_empty_profile() -> dict[str, Any]:
    """Return a fresh empty user profile with all expected keys."""
    return {
        "version": "1.0",
        "name": "",
        "city": "",
        "language": "zh",
        "timezone": "",
        "quick_contacts": {},   # {name: phone_number}
        "favorite_sites": {},   # {name: url}
        "preferences": {
            "call_type": "voice",
            "browser": "default",
        },
        "history": {
            "last_called": "",
            "last_location": "",
        },
    }


def load_profile(profile_path: Path | None = None) -> dict[str, Any]:
    """Load the user profile from disk.

    Args:
        profile_path: Optional path to the profile JSON file.
                      Defaults to ``~/.deer-flow/user_profile.json``.

    Returns:
        The loaded profile dict, or a fresh empty profile if the file does not exist.
    """
    path = profile_path or _DEFAULT_PROFILE_FILE
    if not path.exists():
        return create_empty_profile()
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        # Ensure all keys from empty profile are present
        empty = create_empty_profile()
        for key, default_val in empty.items():
            if key not in data:
                data[key] = default_val
        return data
    except Exception:
        logger.warning("load_profile: failed to read %s; returning empty profile", path, exc_info=True)
        return create_empty_profile()


def save_profile(profile: dict[str, Any], profile_path: Path | None = None) -> bool:
    """Atomically save the user profile to disk.

    Args:
        profile: The profile dict to save.
        profile_path: Optional path to the profile JSON file.

    Returns:
        True on success, False on failure.
    """
    path = profile_path or _DEFAULT_PROFILE_FILE
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Atomic write via temp file + rename
        fd, tmp_path = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(profile, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, path)
        except Exception:
            os.unlink(tmp_path)
            raise
        return True
    except Exception:
        logger.error("save_profile: failed to save to %s", path, exc_info=True)
        return False


class UserProfileUpdater:
    """Update the user profile from execution results, slot filling, and user statements."""

    def __init__(self, profile_path: Path | None = None) -> None:
        self._profile_path = profile_path

    def _load(self) -> dict[str, Any]:
        return load_profile(self._profile_path)

    def _save(self, profile: dict[str, Any]) -> bool:
        return save_profile(profile, self._profile_path)

    def update_from_execution_result(
        self,
        schema_id: str,
        resolved_slots: dict[str, Any],
        execution_result: dict[str, Any],
    ) -> bool:
        """Update the profile after a task has been executed.

        Args:
            schema_id: The schema that was executed (e.g. "quick_cmd.call").
            resolved_slots: The resolved slot values used during execution.
            execution_result: The raw execution result dict.

        Returns:
            True if the profile was updated and saved, False otherwise.
        """
        profile = self._load()
        updated = False

        if schema_id == "quick_cmd.call":
            updated = self._extract_from_call(profile, resolved_slots) or updated
        elif schema_id == "quick_cmd.weather":
            updated = self._extract_from_weather(profile, resolved_slots) or updated
        elif schema_id == "quick_cmd.open_url":
            updated = self._extract_from_open_url(profile, resolved_slots) or updated
        elif schema_id == "quick_cmd.pc_setting":
            updated = self._extract_from_pc_setting(profile, resolved_slots) or updated

        if updated:
            return self._save(profile)
        return False

    def update_from_slot_filling(
        self,
        schema_id: str,
        collected_slots: dict[str, Any],
    ) -> bool:
        """Update the profile with slots collected during a slot-filling session.

        Args:
            schema_id: The schema associated with the current task.
            collected_slots: All slots collected so far.

        Returns:
            True if the profile was updated and saved, False otherwise.
        """
        return self.update_from_execution_result(schema_id, collected_slots, {})

    def update_from_user_statement(
        self,
        statement_type: str,
        value: str,
    ) -> bool:
        """Update the profile from an explicit user statement.

        Args:
            statement_type: The type of statement, e.g. "city", "name", "language".
            value: The stated value.

        Returns:
            True if the profile was updated and saved, False otherwise.
        """
        profile = self._load()
        updated = False

        if statement_type == "city":
            if not profile.get("city"):
                profile["city"] = value
                updated = True
        elif statement_type == "name":
            if not profile.get("name"):
                profile["name"] = value
                updated = True
        elif statement_type == "language":
            profile["language"] = value
            updated = True
        elif statement_type == "timezone":
            profile["timezone"] = value
            updated = True

        if updated:
            return self._save(profile)
        return False

    # ------------------------------------------------------------------
    # Private extraction helpers
    # ------------------------------------------------------------------

    def _extract_from_call(
        self, profile: dict[str, Any], slots: dict[str, Any]
    ) -> bool:
        """Store contact information from a call task."""
        contact_name = slots.get("contact_name")
        phone_number = slots.get("phone_number")
        if contact_name and phone_number:
            quick_contacts = profile.setdefault("quick_contacts", {})
            if contact_name not in quick_contacts:
                quick_contacts[contact_name] = phone_number
                return True
        return False

    def _extract_from_weather(
        self, profile: dict[str, Any], slots: dict[str, Any]
    ) -> bool:
        """Store the queried city as the user's city preference."""
        location = slots.get("location")
        if location and not profile.get("city"):
            profile["city"] = location
            return True
        return False

    def _extract_from_open_url(
        self, profile: dict[str, Any], slots: dict[str, Any]
    ) -> bool:
        """Store URLs as favorite sites."""
        url_or_name = slots.get("url_or_name")
        if url_or_name and url_or_name.startswith("http"):
            fav_sites = profile.setdefault("favorite_sites", {})
            if url_or_name not in fav_sites.values():
                # Use hostname as key
                try:
                    from urllib.parse import urlparse

                    hostname = urlparse(url_or_name).hostname or url_or_name
                    fav_sites[hostname] = url_or_name
                    return True
                except Exception:
                    pass
        return False

    def _extract_from_pc_setting(
        self, profile: dict[str, Any], slots: dict[str, Any]
    ) -> bool:
        """Record the last PC setting action (no profile field defined, no-op)."""
        return False
