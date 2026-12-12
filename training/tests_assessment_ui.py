"""Verify trainee presentation without changing the internal assessment data."""

from types import SimpleNamespace
from pathlib import Path
from xml.etree import ElementTree

from django.contrib.staticfiles import finders
from django.template.loader import render_to_string
from django.test import SimpleTestCase
from django.utils.translation import override

from training.templatetags.assessment_ui import assessment_status


class AssessmentPresentationTests(SimpleTestCase):
    @override("en")
    def test_live_and_overall_mappings_including_unavailable(self):
        cases = [
            (1, "Needs attention", "Needs improvement", "attention"),
            (2, "Finding balance", "Keep practising", "balance"),
            (3, "Making progress", "Good progress", "progress"),
            (4, "Well handled", "Well done", "handled"),
            (5, "Excellent handling", "Excellent work", "excellent"),
            (None, "Listening in progress", "Not enough evidence", "neutral"),
            (0, "Listening in progress", "Not enough evidence", "neutral"),
        ]
        for score, live_label, overall_title, tone in cases:
            with self.subTest(score=score):
                live = render_to_string(
                    "trainee/includes/boundary_coach_live.html",
                    {"boundary_status": SimpleNamespace(score=score)},
                )
                self.assertIn(live_label, live)
                self.assertIn(f"peertrain-assessment-{tone}", live)
                self.assertEqual(live.count('class="peertrain-assessment-icon"'), 1)
                asset = assessment_status(score)["icon_asset"]
                self.assertIn(f'/static/{asset}', live)
                asset_path = finders.find(asset)
                self.assertIsNotNone(asset_path)
                svg = ElementTree.fromstring(Path(asset_path).read_text(encoding="utf-8"))
                self.assertEqual(svg.tag, "{http://www.w3.org/2000/svg}svg")
                self.assertNotIn("Level ", live)
                self.assertNotIn("boundary-scale", live)
                compact = render_to_string(
                    "trainee/includes/assessment_status.html",
                    {"score": score, "compact": True},
                )
                self.assertIn(f'title="{live_label}"', compact)
                self.assertIn(f'class="visually-hidden">{live_label}', compact)
                review = render_to_string(
                    "trainee/session_review.html",
                    {
                        "feedback": SimpleNamespace(overall_score=score),
                        "session": SimpleNamespace(id=1, scenario=SimpleNamespace(title="Practice", boundary_type="AGENCY")),
                    },
                )
                self.assertIn(overall_title, review)
                self.assertIn(f"peertrain-assessment-title peertrain-assessment-{tone}", review)
                self.assertNotIn("Overall observed point", review)
                self.assertNotIn(f"Score {score}/5", review)
                self.assertIn("My notes", review)
                self.assertIn("Reflection", review)
                self.assertLess(review.index("The AI-generated feedback offers one perspective"), review.index('class="review-tabs"'))

    def test_live_feedback_shows_only_concise_saved_item(self):
        live = render_to_string(
            "trainee/includes/boundary_coach_live.html",
            {"boundary_status": SimpleNamespace(score=2),
             "turn_assessments": [SimpleNamespace(trainee_message_id=1, record={}, feedback_type="reflective_prompt", feedback_text="What would keep this sustainable?")]},
        )
        self.assertIn("What would keep this sustainable?", live)
        self.assertNotIn("Expected move", live)
        self.assertNotIn("roleplay_cue", live)

    @override("zh-hans")
    def test_live_feedback_localizes_saved_english_labels(self):
        live = render_to_string(
            "trainee/includes/boundary_coach_live.html",
            {"boundary_status": SimpleNamespace(score=2), "turn_assessments": [
                SimpleNamespace(trainee_message_id=1, record={"boundary_relevant": True},
                                feedback_text="**Boundary tips:** <b>留出空间</b>"),
                SimpleNamespace(trainee_message_id=2, record={}, feedback_text="**Feedback**"),
            ]},
        )
        self.assertIn('class="peertrain-boundary-tip-label">边界处理提示</span>', live)
        self.assertIn("边界处理提示： &lt;b&gt;留出空间&lt;/b&gt;", live)
        self.assertIn(">反馈</p>", live)
        self.assertNotIn("Boundary tips", live)
        self.assertNotIn("**Feedback**", live)
