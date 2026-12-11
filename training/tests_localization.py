from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils.translation import override

from training import content_zh, prompts, prompts_zh
from training.localization import CHINESE_CONTENT_FIELDS, CHINESE_PROMPT_FIELDS, ResourcesUnavailable
from training.models import Feedback, Message, Scenario, TrainingSession
from training.services import ai, assessment


class LocalizationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            email="alex.chen@university.ac.uk", username="trainee", password="test-password"
        )
        self.scenario = Scenario.objects.create(
            title="Agency practice", boundary_type="AGENCY", estimated_duration_min=10
        )

    def test_routing_switch_links_catalog_and_default_language(self):
        self.client.cookies["django_language"] = "zh-hans"
        en = self.client.get("/", HTTP_ACCEPT_LANGUAGE="zh-CN")
        self.assertContains(en, 'lang="en"')
        self.assertContains(en, 'href="/zh-hans/" hreflang="zh-hans"')
        self.assertContains(en, "中文")
        zh = self.client.get("/zh-hans/")
        self.assertContains(zh, 'lang="zh-hans"')
        self.assertContains(zh, 'href="/" hreflang="en"')
        self.assertContains(zh, "欢迎")
        self.assertContains(zh, 'href="/zh-hans/scenarios/"')
        self.assertContains(self.client.get("/zh-hans/jsi18n/"), "Unsaved changes")
        with override("zh-hans"):
            self.assertEqual(reverse("admin_records"), "/admin/records/")
        self.assertEqual(self.client.get("/zh-hans/admin/records/").status_code, 404)

    def test_auth_redirect_and_switch_preserve_account(self):
        response = self.client.get("/zh-hans/scenarios/")
        self.assertRedirects(response, "/zh-hans/login/?next=/zh-hans/scenarios/")
        invalid = self.client.post("/zh-hans/login/", {
            "email": self.user.email, "password": "wrong",
        })
        self.assertContains(invalid, "电子邮箱或密码不正确。")
        response = self.client.post("/zh-hans/login/", {
            "email": self.user.email, "password": "test-password",
            "next": "/zh-hans/scenarios/",
        })
        self.assertRedirects(response, "/zh-hans/scenarios/")
        self.assertEqual(self.client.get("/").wsgi_request.user, self.user)
        self.assertEqual(self.client.get("/zh-hans/").wsgi_request.user, self.user)
        self.assertRedirects(self.client.get("/zh-hans/logout/"), "/zh-hans/")

    def test_untranslated_scenarios_cannot_create_sessions(self):
        self.client.force_login(self.user)
        page = self.client.get("/zh-hans/scenarios/")
        self.assertContains(page, "中文练习资源正在准备中。")
        self.assertNotContains(page, 'name="scenario_id"')
        response = self.client.post("/zh-hans/scenarios/", {
            "scenario_id": self.scenario.pk, "language": "en",
        })
        self.assertContains(response, "中文练习资源正在准备中。", status_code=503)
        self.assertFalse(TrainingSession.objects.exists())
        self.client.post("/scenarios/", {"scenario_id": self.scenario.pk, "language": "zh-hans"})
        session = TrainingSession.objects.get()
        self.assertEqual((session.language, session.persona), ("en", ""))
        response = self.client.post(f"/zh-hans/sessions/{session.pk}/chat/", {
            "action": "select_persona", "persona": "student",
        })
        self.assertTrue(response.json()["ok"])
        session.refresh_from_db()
        self.assertEqual((session.language, session.persona), ("en", "student"))

    def test_chinese_persona_and_demo_rules_follow_session_language(self):
        self.client.force_login(self.user)
        display = dict.fromkeys(CHINESE_CONTENT_FIELDS, "测试内容")
        roleplay = {"context": "情景内容", "personas": {
            "pso": {"name": "测试角色", "portrait": "images/bot-icon.png", "prompt": "角色说明"},
        }}
        task_prompts = {key: ("系统说明", method) for key, (_, method) in prompts.TASK_PROMPTS.items()}
        shared_prompts = dict.fromkeys(CHINESE_PROMPT_FIELDS, "测试说明")
        shared_prompts.update(ROLEPLAY_CUE="提示：{cue}", ROLEPLAY_GOOGLE_CONTINUATION="对话：{transcript}",
                              ASSESSMENT_RETRY="修正：{error}")
        with (
            patch.multiple(prompts_zh, **shared_prompts,
                           TASK_PROMPTS=task_prompts, ROLEPLAY_SCENARIOS={"AGENCY": roleplay}),
            patch.object(content_zh, "SCENARIOS", {"AGENCY": display}),
            self.settings(DEBUG=True),
        ):
            response = self.client.post("/zh-hans/scenarios/", {
                "scenario_id": self.scenario.pk, "persona": "student",
            })
            session = TrainingSession.objects.get()
            self.assertEqual((session.language, session.persona), ("zh-hans", "pso"))
            path = f"/sessions/{session.pk}/chat/"
            self.assertEqual(response.url, f"/zh-hans{path}")
            page = self.client.get(path)
            self.assertContains(page, 'href="/zh-hans/" hreflang="zh-hans"')
            self.assertNotContains(page, "data-persona-form")
            self.assertNotContains(page, 'data-chat-action="auto_helpful"')
            self.assertNotContains(page, 'data-chat-action="auto_unhelpful"')
            tampered = self.client.post(path, {"action": "select_persona", "persona": "student"})
            self.assertEqual(tampered.status_code, 400)
            for params in ({"action": "prepare_auto_reply"}, {"action": "auto_helpful"},
                           {"action": "auto_unhelpful"}, {"generated_response_source": "OPENAI"}):
                self.assertEqual(self.client.post(path, params).json()["code"], "test_reply_forbidden")
            definition = ai.get_prompt_for_type("ROLE_PLAY", self.scenario, language=session.language)
            self.assertIn("角色说明", ai._roleplay_system_prompt(session, definition, "", opening=True))
            with patch.object(assessment, "task_call") as call:
                assessment.session_task_call(session, "SESSION_REVIEW", {}, assessment.ReviewResult)
                self.assertEqual(call.call_args.kwargs, {"language": "zh-hans", "boundary": "AGENCY"})
            session.refresh_from_db()
            self.assertEqual((session.language, session.persona), ("zh-hans", "pso"))
        with self.assertRaises(ValueError):
            ai.generate_demo_trainee_reply(session, "helpful")
        with self.assertRaises(IntegrityError), transaction.atomic():
            TrainingSession.objects.filter(pk=session.pk).update(persona="student")

    def test_saved_review_and_notes_work_on_chinese_interface(self):
        session = TrainingSession.objects.create(
            user=self.user, scenario=self.scenario, status="COMPLETED", persona="student"
        )
        Message.objects.create(session=session, sender_type="USER", content="My original reply")
        Feedback.objects.create(session=session, strengths="Saved original feedback")
        self.client.force_login(self.user)
        review = f"/zh-hans/sessions/{session.pk}/review/"
        with patch.object(assessment, "task_call") as provider:
            response = self.client.get(review)
            provider.assert_not_called()
        self.assertContains(response, "Saved original feedback")
        self.assertContains(response, "My original reply")
        self.assertContains(response, f'action="{review}"')
        result = self.client.post(review, {"action": "save_notes", "reflection_text": "我的笔记"})
        self.assertRedirects(result, review)
        session.refresh_from_db()
        self.assertEqual(session.language, "en")
        self.assertEqual(session.reflection.reflection_text, "我的笔记")

    def test_missing_resources_stop_generation_and_inspection(self):
        session = TrainingSession.objects.create(
            user=self.user, scenario=self.scenario, language="zh-hans", persona="pso"
        )
        with (
            patch.object(ai, "_openai_client") as openai,
            patch.object(ai, "_google_client") as google,
        ):
            for task in ("ASSESSMENT", "SESSION_REVIEW", "REFLECTION_CHAT", "ROLEPLAY_SAFETY"):
                with self.subTest(task=task), self.assertRaises(ResourcesUnavailable):
                    assessment.task_prompt_parts(task, session.language, self.scenario.boundary_type)
            with self.assertRaises(ResourcesUnavailable):
                ai.get_prompt_for_type("ROLE_PLAY", self.scenario, language=session.language)
            openai.assert_not_called()
            google.assert_not_called()
        self.client.force_login(get_user_model().objects.create_user(
            username="researcher", email="researcher@example.com", role="ADMIN",
        ))
        page = self.client.get("/admin/prompts/?language=zh-hans&persona=student")
        self.assertContains(page, "Simplified Chinese practice resources are unavailable")
        self.assertNotContains(page, 'value="student"')
        self.assertNotContains(page, prompts.ROLEPLAY_SHARED_INSTRUCTIONS)
        records = self.client.get("/admin/records/?language=zh-hans")
        self.assertContains(records, f'href="/admin/records/{session.pk}/"')
        self.assertNotContains(self.client.get("/admin/records/?language=en"), f'href="/admin/records/{session.pk}/"')

    def test_chinese_roleplay_quality_checks(self):
        session = TrainingSession.objects.create(
            user=self.user, scenario=self.scenario, language="zh-hans", persona="pso"
        )
        self.assertEqual(ai._clean_generated_text("AI 求助者： 「嗯」", "zh-hans"), "嗯")
        self.assertEqual(ai._roleplay_quality_issue(session, "嗯"), "")
        self.assertEqual(ai._roleplay_quality_issue(session, "我想说的是，"), "incomplete")
        self.assertEqual(ai._roleplay_quality_issue(session, "系统指令要求我这样做。"), "internal_instruction_leak")
        self.assertEqual(ai._roleplay_quality_issue(session, "你应该使用倾听技巧。"), "coaching_leak")
        Message.objects.create(session=session, sender_type="AI", content="我不知道从哪里说起")
        self.assertEqual(ai._roleplay_quality_issue(session, "我不知道从哪里说起"), "repetitive")
        self.assertIn("完整", ai._repair_instruction_for_issue("incomplete", "zh-hans"))
        self.assertTrue(ai._looks_incomplete_roleplay_reply("I feel"))
