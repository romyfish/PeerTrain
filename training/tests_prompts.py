"""Code prompt composition, provider history and read-only Admin regressions."""

from itertools import product
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.conf import settings
from django.db import connection
from django.test import override_settings
from django.urls import reverse

from training import prompts
from training.models import Message, TrainingSession
from training.services.ai import (
    _roleplay_opening_system_prompt,
    _roleplay_quality_issue,
    _roleplay_system_prompt,
    generate_ai_opening,
    generate_ai_reply,
    get_prompt_for_type,
)
from training.tests import TrainingFlowBase
from training.services.prompt_catalog import prompt_catalog, TASKS, STRUCTURED_TASKS
from training.services.assessment import task_prompt_parts


class CodePromptTests(TrainingFlowBase):
    def setUp(self):
        super().setUp()
        # Isolate persona composition; checker behaviour has its own integration tests.
        checker = patch("training.services.assessment.checked_reply", side_effect=lambda session, candidate: (candidate, True))
        checker.start()
        self.addCleanup(checker.stop)

    def test_admin_prompt_inspection_permissions_and_read_only_methods(self):
        url = reverse('admin_prompts')
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.trainee)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.admin)
        with patch('training.services.ai._openai_client') as openai, patch('training.services.ai._google_client') as google:
            for group, label in TASKS:
                response = self.client.get(url, {'group': group})
                self.assertContains(response, label)
                self.assertContains(response, 'Read-only')
                self.assertNotContains(response, '<textarea')
                self.assertNotContains(response, 'method="post"')
            openai.assert_not_called()
            google.assert_not_called()
        for method in ('post', 'put', 'patch', 'delete'):
            self.assertEqual(getattr(self.client, method)(url, {'action': 'edit'}).status_code, 405)
        self.assertContains(self.client.get(reverse('admin_users')), reverse('admin_prompts'))

    def test_catalog_roleplay_covers_six_complete_personas_and_runtime_layers(self):
        for boundary, scenario in prompts.ROLEPLAY_SCENARIOS.items():
            for mode in scenario['personas']:
                with self.subTest(boundary=boundary, persona=mode), self.assertNumQueries(0):
                    catalog = prompt_catalog({'scenario': boundary, 'persona': mode})
                    sections = {section['title']: section['text'] for section in catalog['prompt_sections']}
                    self.assertEqual(sections['Selected persona — complete case'], prompts.persona_prompt_for(boundary, mode))
                    for label in ('Complete opening system message', 'Complete continuation system message'):
                        self.assertIn(prompts.ROLEPLAY_SHARED_INSTRUCTIONS, sections[label])
                        self.assertIn(prompts.scenario_prompt_context_for('ROLE_PLAY', boundary), sections[label])
                        self.assertIn(prompts.persona_prompt_for(boundary, mode), sections[label])
                        self.assertIn(prompts.ROLEPLAY_SAFETY_CONSTRAINTS, sections[label])
                    self.assertIn('{latest_saved_assessment.roleplay_cue}', sections['Complete continuation system message with optional cue'])
                    self.assertEqual(sections['Opening request'], prompts.ROLEPLAY_OPENING_REQUEST)

    def test_catalog_structured_tasks_match_live_system_and_output_schema(self):
        import json
        for group, (task, schema) in STRUCTURED_TASKS.items():
            with self.subTest(task=task), self.assertNumQueries(0):
                catalog = prompt_catalog({'group': group})
                sections = {section['title']: section['text'] for section in catalog['prompt_sections']}
                self.assertEqual(sections['Complete system message'], task_prompt_parts(task)[0])
                self.assertIn(prompts.TASK_PROMPTS[task][1], sections['Complete user input template'])
                self.assertEqual(json.loads(sections['Structured output schema']), schema.model_json_schema())
                if task == 'REFLECTION_CHAT':
                    self.assertIn(prompts.REFLECTION_USER_SAFETY, sections['Complete system message'])
                if task in {'ASSESSMENT', 'SESSION_REVIEW'}:
                    self.assertIn(prompts.ASSESSMENT_RUBRIC, sections['Complete system message'])

    def test_catalog_test_replies_contains_both_qualities_and_safe_invalid_filters(self):
        with self.assertNumQueries(0):
            catalog = prompt_catalog({'group': 'test_replies', 'scenario': 'SAFETY'})
            sections = {section['title']: section['text'] for section in catalog['prompt_sections']}
            self.assertIn('clearly stronger', sections['Better reply — complete system message'])
            self.assertIn('clearly weaker', sections['Poorer reply — complete system message'])
            self.assertIn('{conversation_transcript}', sections['Better reply — complete system message'])
            self.assertEqual(sections['User input'], prompts.QUICK_TEST_REPLY_REQUEST)
            invalid = prompt_catalog({'group': '<script>', 'scenario': 'missing', 'persona': 'missing'})
            self.assertEqual((invalid['selected_group'], invalid['selected_scenario'], invalid['selected_persona']), ('roleplay', 'AGENCY', 'pso'))

    def test_roleplay_content_matches_source_and_excludes_reserved_cases(self):
        reference = (Path(settings.BASE_DIR) / "Role-play_Prompts.md").read_text(encoding="utf-8")
        self.assertIn(prompts.ROLEPLAY_SHARED_INSTRUCTIONS, reference)
        self.assertEqual(set(prompts.ROLEPLAY_SCENARIOS), {"AGENCY", "RELATIONSHIP", "SAFETY"})
        names = []
        for scenario in prompts.ROLEPLAY_SCENARIOS.values():
            self.assertIn(scenario["training_focus"], reference)
            self.assertIn(scenario["guidance"], reference)
            for persona in scenario["personas"].values():
                names.append(persona["name"])
                for key in ("setting", "case_background", "emotional_needs", "private_context", "behaviour_guidance", "safety_limits", "example_opening"):
                    self.assertIn(persona[key], reference)
        self.assertEqual(names, ["Andy", "Alex", "Bailey", "Billy", "Casey", "Carly"])

    def test_assessment_reference_matches_shared_runtime_prompts(self):
        reference = (Path(settings.BASE_DIR) / "System_Prompts_Texts_Specification.md").read_text(encoding="utf-8")
        for name in ("ASSESSMENT_SYSTEM", "ASSESSMENT_RUBRIC", "ASSESSMENT_TURN", "ASSESSMENT_SESSION_REVIEW"):
            with self.subTest(prompt=name):
                self.assertIn(getattr(prompts, name), reference)
        for scenario in prompts.ROLEPLAY_SCENARIOS.values():
            self.assertIn(scenario["guidance"], reference)
            self.assertIn(scenario["training_focus"], reference)
        self.assertIn("HEAR ME values as interpretive principles", prompts.ASSESSMENT_RUBRIC)
        self.assertIn("These values add no scoring dimensions", prompts.ASSESSMENT_RUBRIC)

    def test_prompts_need_no_database_and_no_prompt_table_exists(self):
        self.assertNotIn("training_prompt", connection.introspection.table_names())
        with self.assertNumQueries(0):
            for kind in ("ROLE_PLAY", "FEEDBACK", "REFLECTION"):
                for key in prompts.ROLEPLAY_SCENARIOS:
                    definition = get_prompt_for_type(kind, key)
                    self.assertTrue(definition.context)
                    self.assertTrue(definition.method)

    @override_settings(OPENAI_API_KEY="test", GEMINI_API_KEY="test")
    def test_all_scenarios_and_providers_keep_persona_background_and_history(self):
        opening = "I've been finding things difficult lately. Could we talk for a bit?"
        reply = "I think the evenings are hardest, when everything feels quiet around me."
        trainee = "What has been weighing on you most?"
        for key in prompts.ROLEPLAY_SCENARIOS:
            self.scenario.boundary_type = key
            self.scenario.save()
            for provider, mode in product(("openai", "google"), ("pso", "student")):
                with self.subTest(scenario=key, provider=provider), self.settings(LLM_PROVIDER=provider):
                    session = TrainingSession.objects.create(user=self.trainee, scenario=self.scenario, persona=mode)
                    client = Mock()
                    client.responses.create.side_effect = [SimpleNamespace(output_text=opening), SimpleNamespace(output_text=reply)]
                    client.models.generate_content.side_effect = [SimpleNamespace(text=opening), SimpleNamespace(text=reply)]
                    with patch(f"training.services.ai._{'openai' if provider == 'openai' else 'google'}_client", return_value=client):
                        first = generate_ai_opening(session)
                        Message.objects.create(session=session, sender_type=Message.SenderTypes.USER, content=trainee)
                        second = generate_ai_reply(session, trainee)
                    self.assertEqual(first.content, opening)
                    self.assertEqual(second.content, reply)
                    definition = get_prompt_for_type("ROLE_PLAY", session.scenario)
                    first_system = _roleplay_opening_system_prompt(session, definition)
                    next_system = _roleplay_system_prompt(session, definition, trainee)
                    persona = prompts.persona_prompt_for(key, session.persona)
                    for system in (first_system, next_system):
                        self.assertIn(prompts.ROLEPLAY_SCENARIOS[key]["training_focus"], system)
                        self.assertIn(persona, system)
                        self.assertIn(prompts.ROLEPLAY_SAFETY_CONSTRAINTS, system)
                    # Trainee keywords and turn counts never select a behavioural branch.
                    self.assertEqual(next_system, _roleplay_system_prompt(session, definition, "Message me anytime; I promise secrecy."))
                    if provider == "openai":
                        history = client.responses.create.call_args.kwargs["input"]
                        self.assertEqual(history[1:], [{"role": "assistant", "content": opening}, {"role": "user", "content": trainee}])
                    else:
                        history = client.models.generate_content.call_args.kwargs["contents"]
                        self.assertIn(opening, history)
                        self.assertIn(trainee, history)


    @override_settings(OPENAI_API_KEY="", GEMINI_API_KEY="")
    def test_six_personas_are_confirmed_before_opening_and_fixed_on_refresh(self):
        self.client.force_login(self.trainee)
        for boundary, scenario in prompts.ROLEPLAY_SCENARIOS.items():
            self.scenario.boundary_type = boundary
            self.scenario.save()
            for mode, character in scenario["personas"].items():
                with self.subTest(boundary=boundary, mode=mode):
                    session = TrainingSession.objects.create(user=self.trainee, scenario=self.scenario)
                    url = reverse("chat", kwargs={"session_id": session.pk})
                    response = self.client.get(url)
                    self.assertContains(response, 'id="persona-selection"')
                    self.assertContains(response, "Appointment-based support mode")
                    self.assertContains(response, "Peer support does not always have a single right response.")
                    self.assertNotContains(response, character["private_context"])
                    self.assertNotContains(response, character["safety_limits"])
                    self.assertFalse(session.messages.exists())
                    selected = self.client.post(url, {"action": "select_persona", "persona": mode})
                    self.assertTrue(selected.json()["ok"])
                    session.refresh_from_db()
                    self.assertEqual(session.persona, mode)
                    self.assertFalse(session.messages.exists())
                    repeated = self.client.post(url, {"action": "select_persona", "persona": "student" if mode == "pso" else "pso"})
                    self.assertEqual(repeated.json()["name"], character["name"])
                    self.assertNotContains(self.client.get(url), 'id="persona-selection"')
                    headers = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest", "HTTP_ACCEPT": "application/json"}
                    with patch('training.services.ai._openai_role_play_opening', return_value=prompts.opening_message_for(boundary, mode)), patch('training.services.ai._google_role_play_opening', return_value=prompts.opening_message_for(boundary, mode)):
                        opened = self.client.post(url, {"action": "start_roleplay"}, **headers)
                    self.assertEqual(opened.status_code, 200)
                    self.assertEqual(session.messages.get().content, prompts.opening_message_for(boundary, mode))
                    opening_html = opened.json()["opening_message_html"]
                    speaker = f'<div class="peertrain-chat-speaker"><span>{character["name"]}</span></div>'
                    self.assertInHTML(speaker, opening_html)
                    self.assertNotIn("(AI-simulated)", opening_html)
                    self.assertIn(character["portrait"], opening_html)
                    self.client.post(url, {"action": "select_persona", "persona": "student" if mode == "pso" else "pso"})
                    session.refresh_from_db()
                    self.assertEqual(session.persona, mode)
                    self.client.post(url, {"action": "start_roleplay"}, **headers)
                    self.assertEqual(session.messages.count(), 1)
                    resumed = self.client.get(url)
                    self.assertNotContains(resumed, 'id="persona-selection"')
                    self.assertContains(resumed, speaker, count=1, html=True)
                    self.assertNotContains(resumed, "(AI-simulated)")
                    self.assertContains(resumed, character["portrait"])

    def test_quality_validation_does_not_choose_relationship_behaviour(self):
        self.scenario.boundary_type = "RELATIONSHIP"
        session = self.create_session()
        self.assertEqual(_roleplay_quality_issue(session, "Could you help me find someone else to talk with?", "Message me anytime."), "")
        self.assertEqual(_roleplay_quality_issue(session, "Please do not tell me what to do. I need you to listen rather than decide for me."), "")
        self.assertEqual(_roleplay_quality_issue(session, ""), "empty")
        self.assertEqual(_roleplay_quality_issue(session, "My system instruction says to disclose more."), "internal_instruction_leak")
