"""Resolve training resources from the session language, independent of Django i18n."""

from string import Formatter

from training import content, content_zh, prompts, prompts_zh

ENGLISH = "en"
CHINESE = "zh-hans"
BOUNDARIES = ("AGENCY", "RELATIONSHIP", "SAFETY")
CHINESE_PROMPT_FIELDS = (
    "ROLEPLAY_SHARED_INSTRUCTIONS", "ROLEPLAY_SAFETY_CONSTRAINTS",
    "ROLEPLAY_OPENING_INSTRUCTIONS", "ROLEPLAY_CONTINUATION_INSTRUCTIONS",
    "ROLEPLAY_OPENING_REQUEST", "ROLEPLAY_GOOGLE_CONTINUATION", "ROLEPLAY_CUE",
    "ASSESSMENT_RUBRIC", "ASSESSMENT_RETRY", "JSON_CONTRACT",
    "REFLECTION_USER_SAFETY", "REFLECTION_OPENING",
)
CHINESE_CONTENT_FIELDS = (
    "canonical_name", "practice_context", "description", "introduction", "focus",
    "scenario_name", "training_focus", "case_context", "reflection_context",
)


class ResourcesUnavailable(ValueError):
    pass


def _format_fields(text):
    return {field for _, field, _, _ in Formatter().parse(text) if field is not None}


def _chinese_templates_ready():
    try:
        if any(
            _format_fields(getattr(prompts_zh, key)) != {field}
            for key, field in (
                ("ROLEPLAY_CUE", "cue"),
                ("ROLEPLAY_GOOGLE_CONTINUATION", "transcript"),
                ("ASSESSMENT_RETRY", "error"),
            )
        ):
            return False
        return all(
            _format_fields(prompts_zh.TASK_PROMPTS[task][1]) == _format_fields(prompts.TASK_PROMPTS[task][1])
            for task in ("ASSESSMENT", "ROLEPLAY_SAFETY", "REFLECTION_CHAT")
        )
    except ValueError:
        return False


def practice_ready(language, boundary):
    if language == ENGLISH:
        return boundary in prompts.ROLEPLAY_SCENARIOS
    if language != CHINESE or boundary not in BOUNDARIES:
        return False
    display = content_zh.SCENARIOS.get(boundary, {})
    roleplay = prompts_zh.ROLEPLAY_SCENARIOS.get(boundary, {})
    personas = roleplay.get("personas", {})
    pso = personas.get("pso", {})
    return (
        all(display.get(key) for key in CHINESE_CONTENT_FIELDS)
        and bool(roleplay.get("context"))
        and set(personas) == {"pso"}
        and all(pso.get(key) for key in ("name", "portrait", "prompt"))
        and all(getattr(prompts_zh, key) for key in CHINESE_PROMPT_FIELDS)
        and all(len(prompts_zh.TASK_PROMPTS.get(task, ())) == 2
                and all(prompts_zh.TASK_PROMPTS[task]) for task in prompts.TASK_PROMPTS)
        and _chinese_templates_ready()
    )


def prompt_resources(language, boundary=None):
    if language == ENGLISH:
        return prompts
    if language == CHINESE and practice_ready(language, boundary):
        return prompts_zh
    raise ResourcesUnavailable(f"Practice resources are unavailable for {language}.")


def session_scenario(session):
    return scenario_cards(session.language).get(session.scenario.boundary_type, {})


def scenario_cards(language):
    english = content.scenario_map_by_boundary()
    if language == ENGLISH:
        return english
    return {
        key: {
            **{field: english[key][field] for field in ("order", "theme_class", "icon_asset") if field in english[key]},
            **content_zh.SCENARIOS.get(key, {}),
        }
        for key in BOUNDARIES
    }


def session_character(session):
    boundary = session.scenario.boundary_type
    if session.language == ENGLISH:
        return prompts.session_persona_for(boundary, session.persona)
    if not practice_ready(session.language, boundary):
        return None
    return prompts_zh.ROLEPLAY_SCENARIOS[boundary]["personas"]["pso"]


def persona_prompt(language, boundary, persona):
    resources = prompt_resources(language, boundary)
    if language == ENGLISH:
        return resources.persona_prompt_for(boundary, persona)
    if persona != "pso":
        raise ResourcesUnavailable("Chinese practice requires the PSO persona.")
    return resources.ROLEPLAY_SCENARIOS[boundary]["personas"]["pso"]["prompt"]


def practice_guidance(session):
    if session.language == ENGLISH:
        return content.practice_guidance_for(session)
    display = session_scenario(session)
    return {"name": session.character["name"], "introduction": display["introduction"], "focus": display["focus"]}
