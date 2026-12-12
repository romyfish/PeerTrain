"""Read-only prompt inspection from the same builders used by live requests.

Dynamic inputs are placeholders; this module never reads participant data or
provider settings, and never invokes a model.
"""
import json
from string import Formatter
from types import SimpleNamespace

from training import prompts
from training.localization import CHINESE, ENGLISH, practice_ready, prompt_resources
from training.services import ai, assessment


TASKS = (
    ('roleplay', 'Role-play'),
    ('assessment', 'Turn assessment'),
    ('review', 'Session Review'),
    ('safety', 'Independent safety checker'),
    ('reflection', 'Reflection AI'),
    ('test_replies', 'Quick Test Replies'),
)
STRUCTURED_TASKS = {
    'assessment': ('ASSESSMENT', assessment.AssessmentResult),
    'review': ('SESSION_REVIEW', assessment.ReviewResult),
    'safety': ('ROLEPLAY_SAFETY', assessment.SafetyResult),
    'reflection': ('REFLECTION_CHAT', assessment.ReflectionResult),
}


def section(title, text, note=''):
    return {'title': title, 'text': text, 'note': note}


def prompt_catalog(params):
    group = params.get('group', 'roleplay')
    if group not in dict(TASKS):
        group = 'roleplay'
    boundary = params.get('scenario', 'AGENCY')
    if boundary not in prompts.ROLEPLAY_SCENARIOS:
        boundary = 'AGENCY'
    language = CHINESE if params.get('language') == CHINESE else ENGLISH
    persona_key = 'student' if language == ENGLISH and params.get('persona') == 'student' else 'pso'
    unavailable = ''
    if language == CHINESE and group == 'test_replies':
        unavailable = 'Quick Test Replies are disabled for Chinese sessions.'
    elif not practice_ready(language, boundary):
        unavailable = 'Simplified Chinese practice resources are unavailable for this scenario.'
    sections = []
    character = ''
    if not unavailable:
        resources = prompt_resources(language, boundary)
        character = resources.ROLEPLAY_SCENARIOS[boundary]['personas'][persona_key]['name']
    if not unavailable and group == 'roleplay':
        definition = ai.get_prompt_for_type('ROLE_PLAY', boundary, language=language)
        sections = [
            section('Shared role-play instructions', resources.ROLEPLAY_SHARED_INSTRUCTIONS),
            section('Scenario context', (resources.ROLEPLAY_SCENARIOS[boundary]['context'] if language == CHINESE else resources.scenario_prompt_context_for('ROLE_PLAY', boundary))),
            section('Selected persona — complete case', ai.persona_prompt(language, boundary, persona_key)),
            section('Role-play safety constraints', resources.ROLEPLAY_SAFETY_CONSTRAINTS),
            section('Opening instructions', resources.ROLEPLAY_OPENING_INSTRUCTIONS),
            section('Continuation instructions', resources.ROLEPLAY_CONTINUATION_INSTRUCTIONS),
            section('Complete opening system message', ai.compose_roleplay_prompt(definition, boundary, persona_key, opening=True, language=language),
                'OpenAI: developer message. Gemini: system_instruction.'),
            section('Opening request', resources.ROLEPLAY_OPENING_REQUEST, 'Both providers use this as the user input.'),
            section('Complete continuation system message', ai.compose_roleplay_prompt(definition, boundary, persona_key, language=language),
                'This is the complete message when no private assessment cue is available.'),
            section('Complete continuation system message with optional cue', ai.compose_roleplay_prompt(
                definition, boundary, persona_key, cue='{latest_saved_assessment.roleplay_cue}', language=language),
                'Included only when the latest saved assessment provides a non-empty roleplay_cue.'),
            section('OpenAI continuation input', '{conversation_messages}',
                'Each saved help-seeker message is sent as assistant; each trainee message as user, in transcript order.'),
            section('Gemini continuation input', resources.ROLEPLAY_GOOGLE_CONTINUATION),
        ]
        for issue in ('empty', 'internal_instruction_leak', 'coaching_leak', 'incomplete', 'repetitive'):
            sections.append(section(f'Generation repair instruction — {issue}', ai._repair_instruction_for_issue(issue, language),
                'Only added for a limited generation repair. Every resulting candidate still requires the independent safety check.'))
    elif not unavailable and group in STRUCTURED_TASKS:
        task, schema = STRUCTURED_TASKS[group]
        system, instruction = assessment.task_prompt_parts(task, language, boundary)
        base_system, _ = resources.TASK_PROMPTS[task]
        sections = [section('Base system instructions', base_system)]
        if task in {'ASSESSMENT', 'SESSION_REVIEW'}:
            sections.append(section('Shared assessment rubric', resources.ASSESSMENT_RUBRIC))
        if task == 'ASSESSMENT':
            sections.append(section('Assessment retry instruction',
                assessment.assessment_retry_instruction('{validation_feedback}', language, boundary)))
        if task == 'REFLECTION_CHAT':
            sections.append(section('Real-world participant safety instructions', resources.REFLECTION_USER_SAFETY,
                'Separate from the fictional help-seeker simulation.'))
            sections.append(section('Scripted reflection introduction', resources.REFLECTION_OPENING,
                'An introductory message saved before reflection begins; not an LLM failure response.'))
        sections.append(section('Complete system message', system,
            'OpenAI: system message. Gemini: system_instruction. Includes the runtime JSON and untrusted-context instruction.'))
        if task == 'SESSION_REVIEW':
            user = instruction + '\n\n' + '{"scenario": "{scenario}", "transcript": {transcript_json}, "assessments": {assessments_json}}'
            inputs = 'scenario, transcript (message IDs, speakers and text), assessments (saved per-turn records)'
        else:
            user = instruction
            inputs = ', '.join(dict.fromkeys(name for _, name, _, _ in Formatter().parse(instruction) if name))
        sections.extend([
            section('Complete user input template', user,
                'OpenAI user input / Gemini contents. Braced placeholders are replaced with the explicitly constructed runtime inputs.'),
            section('Dynamic inputs', inputs),
            section('Structured output schema', json.dumps(schema.model_json_schema(), ensure_ascii=False, indent=2),
                'OpenAI text_format / Gemini response_schema. This schema is enforced separately from the prompt text.'),
        ])
    elif not unavailable:
        # This object contains only static scenario metadata and placeholder inputs.
        session = SimpleNamespace(scenario=SimpleNamespace(boundary_type=boundary,
            title=prompts.ROLEPLAY_SCENARIOS[boundary]['introduction'], learning_objectives='{scenario.learning_objectives}'))
        for quality, label in (('helpful', 'Better'), ('unhelpful', 'Poorer')):
            sections.append(section(f'{label} reply — complete system message', ai._trainee_quick_reply_system_prompt(
                session, quality, transcript='{conversation_transcript}', recent_trainee_lines='{recent_trainee_wording}'),
                'Development mode and the designated test account only. OpenAI: developer message; Gemini: system_instruction.'))
            for issue in ('empty', 'incomplete', 'repetitive'):
                sections.append(section(f'{label} reply repair — {issue}', ai._repair_instruction_for_demo_trainee_reply(issue, quality)))
        sections.append(section('User input', prompts.QUICK_TEST_REPLY_REQUEST))
    return {
        'prompt_groups': [{'key': key, 'label': label} for key, label in TASKS],
        'selected_group': group,
        'selected_group_label': dict(TASKS)[group],
        'prompt_scenarios': [{'key': key, 'label': item['introduction']} for key, item in prompts.ROLEPLAY_SCENARIOS.items()],
        'selected_scenario': boundary,
        'selected_persona': persona_key,
        'selected_character': character,
        'selected_language': language,
        'unavailable': unavailable,
        'prompt_sections': sections,
    }
