from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase, override_settings

from training.models import Message, Scenario, TrainingSession
from training.practice_time import practice_timezone


class PracticeTimeTests(TestCase):
    @override_settings(PRACTICE_GEOIP_DATABASE="city.mmdb", PRACTICE_CLIENT_IP_HEADER="HTTP_X_REAL_IP")
    def test_uses_configured_proxy_and_maps_china_to_beijing_time(self):
        request = RequestFactory().get("/", REMOTE_ADDR="127.0.0.1", HTTP_X_REAL_IP="223.5.5.5")
        reader = SimpleNamespace(InvalidDatabaseError=ValueError)
        with patch.dict("sys.modules", maxminddb=reader), patch("training.practice_time._ip_database") as db:
            db.return_value.get.return_value = {
                "country": {"iso_code": "CN"},
                "location": {"time_zone": "Asia/Urumqi"},
            }
            self.assertEqual(practice_timezone(request).key, "Asia/Shanghai")
            db.return_value.get.assert_called_once_with("223.5.5.5")
            db.return_value.get.return_value = {"location": {"time_zone": "America/Los_Angeles"}}
            self.assertEqual(practice_timezone(request).key, "America/Los_Angeles")
            db.return_value.get.return_value = {"location": {"time_zone": "Not/AZone"}}
            self.assertIsNone(practice_timezone(request))

    @override_settings(PRACTICE_GEOIP_DATABASE="city.mmdb", PRACTICE_CLIENT_IP_HEADER="")
    def test_untrusted_proxy_header_is_ignored(self):
        request = RequestFactory().get("/", REMOTE_ADDR="127.0.0.1", HTTP_X_REAL_IP="223.5.5.5")
        self.assertIsNone(practice_timezone(request))

    @override_settings(PRACTICE_GEOIP_DATABASE="city.mmdb", PRACTICE_CLIENT_IP_HEADER="")
    def test_existing_and_ajax_timestamps_share_display_timezone(self):
        user = get_user_model().objects.create_user(email="time@example.com", username="time")
        scenario = Scenario.objects.create(title="Agency", boundary_type="AGENCY", estimated_duration_min=10)
        session = TrainingSession.objects.create(user=user, scenario=scenario, language="zh-hans", persona="pso")
        message = Message.objects.create(session=session, sender_type="AI", content="我想聊聊家里的事。")
        Message.objects.filter(pk=message.pk).update(created_at=datetime(2026, 12, 12, 10, 25, tzinfo=UTC))
        self.client.force_login(user)
        url = f"/zh-hans/sessions/{session.pk}/chat/"
        reader = SimpleNamespace(InvalidDatabaseError=ValueError)
        with patch.dict("sys.modules", maxminddb=reader), patch("training.practice_time._ip_database") as db:
            db.return_value.get.return_value = {"country": {"iso_code": "CN"}}
            page = self.client.get(url, REMOTE_ADDR="223.5.5.5")
            opening = self.client.post(url, {"action": "start_roleplay"}, REMOTE_ADDR="223.5.5.5",
                                       HTTP_ACCEPT="application/json", HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertContains(page, "主体性边界——尊重对方的自主选择")
        self.assertContains(page, 'data-practice-timezone="Asia/Shanghai"')
        self.assertContains(page, 'datetime="2026-12-12T18:25:00+08:00"')
        self.assertIn('datetime="2026-12-12T18:25:00+08:00"', opening.json()["opening_message_html"])
        self.assertContains(self.client.get(url), "data-browser-time")
        message.refresh_from_db()
        self.assertEqual(message.created_at, datetime(2026, 12, 12, 10, 25, tzinfo=UTC))
