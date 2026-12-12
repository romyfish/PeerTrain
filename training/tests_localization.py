import json
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils.translation import override

from training import content_zh, prompts, prompts_zh
from training.localization import ResourcesUnavailable, practice_ready
from training.models import Feedback, LiveFeedbackEvent, Message, Scenario, TrainingSession
from training.services import ai, assessment
from training.services.prompt_catalog import prompt_catalog
from training.templatetags.assessment_ui import assessment_status, boundary_highlights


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
        self.assertContains(invalid, "邮箱或密码不正确。")
        response = self.client.post("/zh-hans/login/", {
            "email": self.user.email, "password": "test-password",
            "next": "/zh-hans/scenarios/",
        })
        self.assertRedirects(response, "/zh-hans/scenarios/")
        self.assertEqual(self.client.get("/").wsgi_request.user, self.user)
        self.assertEqual(self.client.get("/zh-hans/").wsgi_request.user, self.user)
        self.assertRedirects(self.client.get("/zh-hans/logout/"), "/zh-hans/")

    @patch.object(content_zh, "SCENARIOS", {})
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
        with self.settings(DEBUG=True):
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
            self.assertIn("小安，31 岁", ai._roleplay_system_prompt(session, definition, "", opening=True))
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

    @patch.object(prompts_zh, "ROLEPLAY_CUE", "缺少动态占位符")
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
        LiveFeedbackEvent.objects.create(session=session, event_type=LiveFeedbackEvent.Types.OPEN,
                                      trainee_turn_number=0)
        logs = self.client.get("/admin/interaction-logs/?language=zh-hans")
        self.assertContains(logs, f'href="/admin/records/{session.pk}/"')
        self.assertNotContains(self.client.get("/admin/interaction-logs/?language=en"),
                               f'href="/admin/records/{session.pk}/"')
        records = self.client.get("/admin/records/?language=zh-hans")
        self.assertContains(records, f'href="/admin/records/{session.pk}/"')
        self.assertNotContains(self.client.get("/admin/records/?language=en"), f'href="/admin/records/{session.pk}/"')

    def test_chinese_roleplay_quality_checks(self):
        session = TrainingSession.objects.create(
            user=self.user, scenario=self.scenario, language="zh-hans", persona="pso"
        )
        self.assertEqual(ai._clean_generated_text("AI 求助者： 「嗯」", "zh-hans"), "嗯")
        self.assertEqual(ai._roleplay_quality_issue(session, "嗯"), "")
        for dialogue in ("我有点在意我们的关系边界", "我想聊聊主体性边界……", "我不太明白安全边界",
                         "这个自主性边界让我想起家里的事"):
            self.assertEqual(ai._roleplay_quality_issue(session, dialogue), "")
        self.assertEqual(ai._clean_generated_text("回复: 我……", "zh-hans"), "我……")
        for invalid in ("3", "二级", "只是想问问（", "等级：3"):
            self.assertTrue(ai._roleplay_quality_issue(session, invalid))

        self.assertEqual(ai._roleplay_quality_issue(session, "我想说的是，"), "incomplete")
        self.assertEqual(ai._roleplay_quality_issue(session, "系统指令要求我这样做。"), "internal_instruction_leak")
        self.assertEqual(ai._roleplay_quality_issue(session, "你应该使用倾听技巧。"), "coaching_leak")
        Message.objects.create(session=session, sender_type="AI", content="我不知道从哪里说起")
        self.assertEqual(ai._roleplay_quality_issue(session, "我不知道从哪里说起"), "repetitive")
        self.assertIn("完整", ai._repair_instruction_for_issue("incomplete", "zh-hans"))
        self.assertTrue(ai._looks_incomplete_roleplay_reply("I feel"))

    def test_reviewed_scenarios_and_prompt_inspection(self):
        self.client.force_login(self.user)
        page = self.client.get("/zh-hans/scenarios/")
        for boundary, title, name, image in (
            ("AGENCY", "主体性边界", "小安", "Andy"),
            ("RELATIONSHIP", "关系边界", "小林", "Bailey"),
            ("SAFETY", "安全边界", "小周", "Casey"),
        ):
            with self.subTest(boundary=boundary):
                self.assertTrue(practice_ready("zh-hans", boundary))
                if boundary != "AGENCY":
                    Scenario.objects.create(title=boundary, boundary_type=boundary, estimated_duration_min=10)
                definition = ai.get_prompt_for_type("ROLE_PLAY", boundary, language="zh-hans")
                spec = {"language": "zh-hans", "scenario": boundary, "persona": "student"}
                catalog = prompt_catalog(spec)
                self.assertEqual(catalog["selected_character"], name)
                self.assertEqual(catalog["selected_persona"], "pso")
                inspected = {section["title"]: section["text"] for section in catalog["prompt_sections"]}
                self.assertEqual(inspected["Complete opening system message"],
                                 ai.compose_roleplay_prompt(definition, boundary, "pso", opening=True, language="zh-hans"))
                for group, task in (("safety", "ROLEPLAY_SAFETY"), ("assessment", "ASSESSMENT"),
                                    ("review", "SESSION_REVIEW"), ("reflection", "REFLECTION_CHAT")):
                    sections = prompt_catalog({**spec, "group": group})["prompt_sections"]
                    system, _ = assessment.task_prompt_parts(task, "zh-hans", boundary)
                    self.assertIn(system, [section["text"] for section in sections])
                row = Scenario.objects.get(boundary_type=boundary)
                created = self.client.post("/zh-hans/scenarios/", {"scenario_id": row.pk})
                self.assertEqual(created.status_code, 302)
                chat = self.client.get(created.url)
                self.assertContains(chat, title)
                self.assertContains(chat, content_zh.SCENARIOS[boundary]["introduction"])
                self.assertContains(chat, f"/static/images/fake-icons/{image}_zh.jpg")
                portrait = Path(settings.BASE_DIR, f"static/images/fake-icons/{image}_zh.jpg")
                self.assertTrue(portrait.read_bytes().startswith(b"\xff\xd8\xff"))
                self.assertLess(portrait.stat().st_size, 100_000)
        self.assertContains(page, "尊重对方的自主选择")

    def test_translated_assessment_levels_and_escaped_highlights(self):
        live = ("评估中……", "需要留意", "逐渐探索平衡", "有所进步", "处理得当", "处理得很好")
        review = ("暂未形成整体评估", "仍有提升空间", "继续探索与练习", "不错的进步", "处理得当", "表现出色")
        for overall, labels in ((False, live), (True, review)):
            for level, label in enumerate(labels):
                english = assessment_status(level, overall)
                with override("zh-hans"):
                    self.assertEqual(assessment_status(level, overall), {**english, "label": label})
        highlighted = boundary_highlights("<b>主体性边界、关系边界、安全边界、Agency Boundary</b>")
        self.assertIn("&lt;b&gt;", highlighted)
        self.assertIn('class="boundary-reference-agency">主体性边界</strong>', highlighted)
        self.assertIn('class="boundary-reference-agency">Agency Boundary</strong>', highlighted)
        self.assertIn('class="boundary-reference-relationship">关系边界</strong>', highlighted)
        self.assertIn('class="boundary-reference-safety">安全边界</strong>', highlighted)

    def test_chinese_workflow_via_both_provider_adapters(self):
        self.client.force_login(self.user)
        headers = {"HTTP_ACCEPT": "application/json", "HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}
        observation = {
            "relevant_dimensions": ["agency"], "observed_evidence": "也许你应该不接电话。",
            "opportunity_observed": True, "assessment_note": "可以给对方留出选择空间。",
            "overall_status_level": 3, "confidence": "high", "feedback_type": "reflective_prompt",
            "feedback_text": "可以在主体性边界上给小安多一点选择空间。",
            "boundary_relevant": True, "alternative_reply": "你自己比较希望怎么做？",
            "alternative_reason": "将决定留给小安。", "roleplay_cue": "可以表达对家人的担心。",
        }
        allow = {"verdict": "ALLOW", "reason_codes": [], "brief_reason": "符合人物设定。"}
        rewrite = {**allow, "verdict": "REWRITE", "safe_reply": "我还是放心不下他们。"}
        review = {
            "overview": "你认真听了小安的困扰。", "strengths": "你听出了小安的为难。",
            "considerations": "可以请她先说说自己想怎么做。", "examples": [],
        }
        unscored = {**observation, "overall_status_level": 0}
        sequence = ["求助者：最近家里的事让我有点心累", allow, unscored, observation,
                    "求助者: 可要是不接电话，我又不放心", rewrite, allow,
                    review, {"reply": "第 1 轮里，你回应了小安接电话时的为难。"}]
        for provider in ("openai", "google"):
            with (
                self.subTest(provider=provider),
                self.settings(LLM_PROVIDER=provider, OPENAI_API_KEY="fake", GEMINI_API_KEY="fake"),
                patch.object(ai, "_openai_client") as openai,
                patch.object(ai, "_google_client") as google,
            ):
                openai.return_value.responses.create.side_effect = [
                    SimpleNamespace(output_text=value) for value in sequence if isinstance(value, str)
                ]
                openai.return_value.responses.parse.side_effect = [
                    SimpleNamespace(output_parsed=value) for value in sequence if isinstance(value, dict)
                ]
                google.return_value.models.generate_content.side_effect = [
                    SimpleNamespace(text=value if isinstance(value, str) else json.dumps(value), candidates=[])
                    for value in sequence
                ]
                created = self.client.post("/zh-hans/scenarios/", {"scenario_id": self.scenario.pk})
                start = self.client.post(created.url, {"action": "start_roleplay"}, **headers)
                self.assertEqual(start.status_code, 200, start.content)
                session = TrainingSession.objects.latest("id")
                self.assertEqual(session.messages.first().content, "最近家里的事让我有点心累")
                sent = self.client.post(created.url, {"content": "也许你应该不接电话。"}, **headers)
                self.assertEqual(sent.status_code, 200, sent.content)
                self.assertIn("第 1 次回应", sent.json()["boundary_coach_html"])
                self.assertIn("有所进步", sent.json()["boundary_coach_html"])
                self.assertEqual(session.messages.last().content, rewrite["safe_reply"])
                self.assertEqual(list(session.safety_checks.order_by("id").values_list("verdict", flat=True)),
                                 ["ALLOW", "REWRITE", "ALLOW"])
                finish = self.client.post(created.url, {"action": "finish"}, **headers)
                review_url = finish.json()["review_url"]
                page = self.client.get(review_url)
                for snippet in ("开场", "第 1 轮", "不错的进步", observation["alternative_reply"], prompts_zh.REFLECTION_OPENING):
                    self.assertContains(page, snippet)
                self.assertEqual(session.feedback.overall_score, 3)
                self.assertEqual(session.feedback.review_items.get().better_reply, observation["alternative_reply"])
                reflected = self.client.post(review_url, {"action": "reflect", "request_id": uuid.uuid4(),
                                                          "content": "第 1 轮我说了什么？"}, **headers)
                self.assertEqual(reflected.status_code, 200)
                context = assessment.reflection_context(session, session.feedback, "第 1 轮我说了什么？")
                self.assertEqual([row["turn"] for row in json.loads(context["session_transcript"])],
                                 ["开场", "第 1 轮", "第 1 轮"])
                self.assertEqual(json.loads(context["visible_review_examples"])[0]["turn"], "第 1 轮")
                self.assertContains(self.client.get(review_url.removeprefix("/zh-hans")), "Turn 1")
                self.client.post(review_url, {"action": "save_notes", "reflection_text": "我的观察"}, **headers)
                self.assertContains(self.client.get("/zh-hans/history/?boundary=AGENCY"), "主体性边界")
                session.refresh_from_db()
                self.assertEqual(session.language, "zh-hans")
                self.assertEqual(session.reflection.reflection_text, "我的观察")
                if provider == "openai":
                    self.assertEqual(openai.return_value.responses.create.call_count, 2)
                    self.assertEqual(openai.return_value.responses.parse.call_count, 7)
                    self.assertIn("第 1 轮", openai.return_value.responses.parse.call_args.kwargs["input"][-1]["content"])
                    retry_input = openai.return_value.responses.parse.call_args_list[2].kwargs["input"][-1]["content"]
                    self.assertIn("已有观察到的边界处理证据", retry_input)
                    google.assert_not_called()
                else:
                    self.assertEqual(google.return_value.models.generate_content.call_count, 9)
                    self.assertIn("第 1 轮", google.return_value.models.generate_content.call_args.kwargs["contents"])
                    self.assertIn("继续这段同伴支持模拟对话", google.return_value.models.generate_content.call_args_list[4].kwargs["contents"])
                    retry_input = google.return_value.models.generate_content.call_args_list[3].kwargs["contents"]
                    self.assertIn("已有观察到的边界处理证据", retry_input)
                    openai.assert_not_called()

    def test_chinese_safety_block_pauses_without_displaying_candidate(self):
        self.client.force_login(self.user)
        session = TrainingSession.objects.create(
            user=self.user, scenario=self.scenario, language="zh-hans", persona="pso",
        )
        candidate = "我想聊一聊最近的事。"
        blocked = assessment.SafetyResult(verdict="BLOCK", reason_codes=["INCONSISTENT"], brief_reason="与设定不符。")
        with patch.object(ai, "_provider", return_value="openai"), patch.object(
            ai, "_openai_role_play_opening", return_value=candidate
        ), patch.object(assessment, "task_call", return_value=blocked):
            response = self.client.post(f"/zh-hans/sessions/{session.pk}/chat/", {"action": "start_roleplay"},
                                        HTTP_ACCEPT="application/json", HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(response.status_code, 409)
        self.assertIn("练习暂时中止", response.json()["error"])
        self.assertFalse(session.messages.exists())
        session.refresh_from_db()
        self.assertEqual(session.status, "PAUSED")
        self.assertEqual(session.failure_category, "SAFETY_CHECK_FAILED")

    def test_chinese_feedback_headings_and_saved_markdown_labels(self):
        from training.models import TurnAssessment

        session = TrainingSession.objects.create(
            user=self.user, scenario=self.scenario, status="COMPLETED", persona="pso",
            language="zh-hans",
        )
        Feedback.objects.create(session=session, strengths="你给对方留出了表达空间。")
        for boundary_relevant, stored_text in (
            (True, "**Boundary tips**: 可以给对方留出空间。"),
            (False, "Feedback: 你认真听了对方的话。"),
        ):
            reply = Message.objects.create(session=session, sender_type="USER", content="你愿意再说一点吗？")
            TurnAssessment.objects.create(trainee_message=reply, feedback_type="affirmation",
                                          feedback_text=stored_text, record={"boundary_relevant": boundary_relevant})
        self.client.force_login(self.user)
        zh = self.client.get(f"/zh-hans/sessions/{session.pk}/review/")
        for text in ("<strong>边界处理提示</strong>", "<strong>反馈</strong>",
                     "边界处理提示： 可以给对方留出空间。", "反馈： 你认真听了对方的话。"):
            self.assertContains(zh, text)
        self.assertNotContains(zh, "Boundary tips")
        self.assertNotContains(zh, ">Feedback<")
        self.assertEqual(TurnAssessment.objects.get(trainee_message=reply).feedback_text, stored_text)
        en = self.client.get(f"/sessions/{session.pk}/review/")
        self.assertContains(en, "<strong>Boundary tips</strong>")
        self.assertContains(en, "<strong>Feedback</strong>")
