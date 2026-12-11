# PeerTrain localization

English uses the existing unprefixed URLs. Simplified Chinese uses `/zh-hans/` for participant pages, including sign-in, registration, chat, review and their AJAX endpoints. Django selects the interface language from the URL. The top navigation links to the other language’s homepage on the same origin, so the authentication session is shared and the link participates in the chat and unsaved-notes navigation guards. Research administration, Django admin and administrator registration use their existing English routes.

## Interface catalogs

Use Django’s `translate` and `blocktranslate` tags in templates, `gettext` for runtime Python strings and `gettext_lazy` for form fields, validators and other declarations evaluated at import time. Preserve named placeholders so translators can change word order. JavaScript uses `gettext` from the language-prefixed JavaScript catalog loaded by the base templates. Reverse named URLs in views and templates, and pass resolved URLs to JavaScript in form actions or data attributes.

Install GNU gettext on the development machine if needed. Homebrew users can run `brew install gettext` and add `$(brew --prefix gettext)/bin` to their shell’s PATH if the commands are missing. Check with `gettext --version`, `msgfmt --version` and `xgettext --version`.

From the project root, using the project’s virtual environment:

```sh
python manage.py makemessages -l zh_Hans --ignore=.venv
python manage.py makemessages -l zh_Hans -d djangojs --ignore=.venv
python manage.py compilemessages --ignore=.venv
```

Edit `locale/zh_Hans/LC_MESSAGES/django.po` for server and template strings and `djangojs.po` for browser strings. Review fuzzy and obsolete entries and verify the compiled result on a Chinese URL. Django uses `zh_Hans` as the directory name and `zh-hans` as the URL and session language code.

Commit both source catalogs and compiled `.mo` files. On PythonAnywhere, deploy the repository’s `locale/` directory alongside the Django code, apply the database migration, run the usual `collectstatic` step and reload the web app. Django reads the compiled catalogs at runtime without gettext executables on the server. The existing update script already runs the migration and static collection.

## Session language and research

Migration `0036_trainingsession_language` defaults existing sessions to `en`. Session creation takes the language from the scenario page URL. Subsequent requests use the session’s stored language for persona, scenario guidance, role-play, assessment, safety checks, session review and reflection. Changing the interface URL preserves stored conversations, assessments, feedback and notes.

Chinese practice uses PSO for Agency, Relationship and Safety. A database constraint enforces the Chinese persona rule. The Chinese chat view skips the persona selector and rejects demo actions or forged demo reply sources. English sessions retain both personas and their existing test-account controls.

Research records and interaction logs can be filtered by session language. Record details show the language, and the deployment database export preserves it in the copied rows and in the manifest’s `session_languages` mapping. Prompt Inspection uses the runtime system-prompt builders with static placeholders. Select a language and scenario to inspect available prompts. The Chinese view offers PSO and reports missing resources.

## Preparing the Chinese practice resources

`training/content.py` and `training/prompts.py` contain the English source. Use the existing Scenario rows and the same boundary keys. Populate the Chinese modules after translation and review.

- In `content_zh.SCENARIOS`, add each boundary’s display fields `canonical_name`, `practice_context`, `description`, `introduction` and `focus`. Add the runtime context fields `scenario_name`, `training_focus`, `case_context` and `reflection_context`. Keep private case details out of display, assessment and reflection context.
- In `prompts_zh.ROLEPLAY_SCENARIOS`, add each boundary’s private `context` and its `personas["pso"]` entry with `name`, `portrait` and the complete `prompt`. Include the appropriate relationship-availability and safety guidance in the relevant resources.
- Populate the shared role-play instructions, provider inputs and structured task prompts. Retain the format fields from the English task prompts, plus `{cue}` in `ROLEPLAY_CUE`, `{transcript}` in `ROLEPLAY_GOOGLE_CONTINUATION` and `{error}` in `ASSESSMENT_RETRY`. Preserve internal field names, enum values, rubric criteria, scoring anchors, review triggers and JSON contracts. The shared validators and schemas still apply.
- Review the Chinese repair lines and quality checks with native speakers. Test natural short replies, obvious cut-offs, prefix removal, instruction leakage, repetition and safety rewrites before enabling participant access.

`training/localization.py` checks that the requested Chinese scenario has display and PSO resources and that all shared task resources are present before practice can start. Missing resources block model calls for that language. Keep draft material outside the runtime mappings until it is approved. The current mappings are empty, so all Chinese practice starts are disabled. Remaining work includes manually reviewing the training and research copy, translating and validating the scenario and prompt bundles, and running end-to-end Chinese practice sessions with both supported model providers.
