"""Tests for UserProfileUpdater and related helpers."""

import json
from pathlib import Path

import pytest

from deerflow.va.user_profile.updater import (
    UserProfileUpdater,
    create_empty_profile,
    load_profile,
    save_profile,
)


class TestCreateEmptyProfile:
    def test_create_empty_profile_structure(self):
        profile = create_empty_profile()
        assert isinstance(profile, dict)
        assert "version" in profile
        assert profile["version"] == "1.0"
        assert "name" in profile
        assert "city" in profile
        assert "language" in profile
        assert "timezone" in profile
        assert "quick_contacts" in profile
        assert isinstance(profile["quick_contacts"], dict)
        assert "favorite_sites" in profile
        assert isinstance(profile["favorite_sites"], dict)
        assert "preferences" in profile
        assert "history" in profile


class TestSaveAndLoadProfile:
    def test_save_and_load_profile(self, tmp_path):
        profile_path = tmp_path / "user_profile.json"
        profile = create_empty_profile()
        profile["city"] = "北京"

        ok = save_profile(profile, profile_path)
        assert ok is True
        assert profile_path.exists()

        loaded = load_profile(profile_path)
        assert loaded["city"] == "北京"

    def test_load_nonexistent_returns_empty(self, tmp_path):
        path = tmp_path / "nonexistent.json"
        loaded = load_profile(path)
        assert loaded["version"] == "1.0"
        assert loaded["city"] == ""


class TestUpdateFromSlotFilling:
    def test_update_from_slot_filling_call(self, tmp_path):
        """Filling contact_name + phone_number for a CALL task updates quick_contacts."""
        profile_path = tmp_path / "user_profile.json"
        updater = UserProfileUpdater(profile_path=profile_path)

        collected_slots = {"contact_name": "爸爸", "phone_number": "13900139000"}
        result = updater.update_from_slot_filling("quick_cmd.call", collected_slots)
        assert result is True

        loaded = load_profile(profile_path)
        assert loaded["quick_contacts"].get("爸爸") == "13900139000"

    def test_no_update_if_contact_already_exists(self, tmp_path):
        """Existing contacts are not overwritten."""
        profile_path = tmp_path / "user_profile.json"
        profile = create_empty_profile()
        profile["quick_contacts"]["妈妈"] = "13800138000"
        save_profile(profile, profile_path)

        updater = UserProfileUpdater(profile_path=profile_path)
        result = updater.update_from_slot_filling(
            "quick_cmd.call", {"contact_name": "妈妈", "phone_number": "99999999"}
        )
        # Should return False because contact already exists
        assert result is False

        loaded = load_profile(profile_path)
        assert loaded["quick_contacts"]["妈妈"] == "13800138000"


class TestUpdateFromExecutionResult:
    def test_update_from_execution_result_weather(self, tmp_path):
        """A weather query with a location fills the city field if empty."""
        profile_path = tmp_path / "user_profile.json"
        updater = UserProfileUpdater(profile_path=profile_path)

        result = updater.update_from_execution_result(
            "quick_cmd.weather", {"location": "广州"}, {}
        )
        assert result is True

        loaded = load_profile(profile_path)
        assert loaded["city"] == "广州"


class TestUpdateFromUserStatement:
    def test_update_from_user_statement_city(self, tmp_path):
        """An explicit city statement updates the city field."""
        profile_path = tmp_path / "user_profile.json"
        updater = UserProfileUpdater(profile_path=profile_path)

        result = updater.update_from_user_statement("city", "成都")
        assert result is True

        loaded = load_profile(profile_path)
        assert loaded["city"] == "成都"

    def test_no_overwrite_existing_city(self, tmp_path):
        """An existing city is NOT overwritten by a new statement."""
        profile_path = tmp_path / "user_profile.json"
        profile = create_empty_profile()
        profile["city"] = "北京"
        save_profile(profile, profile_path)

        updater = UserProfileUpdater(profile_path=profile_path)
        result = updater.update_from_user_statement("city", "上海")
        assert result is False

        loaded = load_profile(profile_path)
        assert loaded["city"] == "北京"

    def test_update_language(self, tmp_path):
        """Language is always overwritten (no guard)."""
        profile_path = tmp_path / "user_profile.json"
        updater = UserProfileUpdater(profile_path=profile_path)

        updater.update_from_user_statement("language", "en")
        loaded = load_profile(profile_path)
        assert loaded["language"] == "en"
