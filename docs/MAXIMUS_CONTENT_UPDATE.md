# MAXIMUS — безопасное обновление анонсов после первого облачного выпуска

Дата: 12.12.2026. Состояние DESIGN_READY / implementation and real rollout WAITING. Связано с #211 C02, #206 E04, #223 R05. Текущий Worker испытан и Telegram зарегистрирован; не менять его до пользовательской приёмки. Не объявлять обновления автоматическими.

## 1. Выбор

| Вариант | Польза | Риск / решение |
| --- | --- | --- |
| Загружать events.json из GitHub Pages при каждом сообщении | Нет отдельного upload | Новая сетевая зависимость, rate/cache/propagation, неатомарная публикация, проверка доверия и схемы; отказ может затронуть ответы. Не внедрять сейчас. |
| KV/R2 для реестра | Независимая публикация данных | Новые ресурсы, разрешения, согласование, отдельный lifecycle; не требуется для текущего небольшого реестра. |
| Неактивная версия с проверенным новым bundle | Точный source/digest, повторяемая сборка и rollback на предыдущую enabled version | Требуется отдельный lifecycle update, проверка совместимости DO и реальная приёмка. Выбран для следующего этапа. |

Факт: текущий command-core импортирует registry snapshot и portal/content.mjs; изменение сайта не обновляет облачный bundle. Текущий 0.1.99/0.2.0 digest gate обнаруживает расхождение. Не ослаблять его до фактического нового доказательства. Стабильный webhook URL и секрет не меняются при переключении версии. Никаких автоматических повторов setWebhook.

## 2. Предлагаемый lifecycle

1. **U01 — допуск источника (offline):** approved event registry или согласованный итог из формы; exact trusted main SHA/tag/CI; сравнение всех защищённых файлов Worker, конфигурации, зависимостей, схемы/модели ledger и импортируемых данных. Разрешить только reviewed content changes в отдельном профиле, не произвольное изменение кода. Сборка pinned Node/npm/Wrangler dry-run, SHA-256 единственного ESM, workerd с текущими событиями/границами дат и дублями; доказать приёмку старой и новой версии. Если одинаковый digest — NOOP, без upload.
2. **U02 — read-only preflight:** точно текущие enabled version и deployment ID/time/source/100%, matching historical source/digest, точный approved webhook, known namespace ID, оба secret binding без значений, MAXIMUS_ENABLED=1, прежний runtime, нет незапланированных версий и миграций. Проверить main и Telegram состояние до/после. Не требовать пустой webhook как в first rollout.
3. **U03 — отдельный protected upload:** ровно один GA Versions API POST deploy=false, новый exact module, явное inherit от проверенного enabled UUID для DELIVERY и обоих secret bindings; не latest и не копировать секреты из read. Не повторять migrations/exports, не отправлять одновременно env и bindings; сверить точный payload по официальному API. Привязка MAXIMUS_ENABLED=1. После upload независимый GET новой версии, точные bytes/digest, bindings/namespace/metadata, unchanged active deployment and webhook. Не повторять неопределённый POST, recovery read-only с временным окном и уникальностью.
4. **U04 — отдельная protected activation:** свежие exact main/CI/tag и proof, shared maximus-production concurrency, один POST deployment 100% на новый UUID, canonical list/detail/list подтверждение нового ID/created_on/source/strategy/100%, previous enabled UUID must be exact; никакой force, rollback не автоматический. После переключения read-only probes 403/400, enabled source/digest/namespace and Telegram route, реальная команда владельца. Version URLs не генерируются для Worker, реализующего Durable Object, не включать preview для обхода.
5. **U05 — live rollback and acceptance:** откат только на ранее подтверждённый **enabled** UUID, exact same namespace and compatible schema, independently verify active/previous deployment. Не использовать первый disabled rollback с подключённым Telegram. Откат создаёт новый deployment и не восстанавливает состояние SQLite. Сохранять ledger/queue, не сбрасывать и не регистрировать webhook снова. Учитывать смену версий не одновременно во всех локациях, совместимость в обоих направлениях и возможный reset DO. При неопределённости — REVIEW, read-only recovery, без второго POST.
6. **U06 — операционная приёмка:** новая запись и подтверждённый итог корректно отражаются на сайте и в боте после фактического rollout; exact release evidence (source/sha/digest/version/deployment/CI) хранится без secrets/chat IDs. Проверить один ответ на новые /start и /help, ленту, Mini App; сохранить previous enabled rollback target; не считать очередь 0 или HTTP 2xx доказательством доставки.

## 3. Границы текущего релиза

0.2.0 first cloud release не включает доказанный general content rollout. До первого live acceptance не создавать третью cloud version. После него либо пройти U01–U06 до следующего содержательного изменения, либо явно согласовать ограниченный scope 0.2.0; не закрывать C02/E04 как полностью выполненные. Формы мероприятий могут создать проверенный непубликуемый draft без изменения registry. Не публиковать фиктивную встречу и не подтверждать итог до реального события. Если новый согласованный материал изменяет bundle, текущий release gate блокирует его до отдельного rollout. Live post-registration rollback и автоматизация публикации остаются открытыми задачами.

## 4. Первичные источники

- [Versions and deployments](https://developers.cloudflare.com/workers/versions-and-deployments/): независимый upload и deployment, version retention, propagation, storage state не входит в version.
- [Create Worker Version](https://developers.cloudflare.com/api/workers/versions/methods/create/): exact version_id наследования только на GA Workers endpoint, deploy flag, secret values omitted, env/bindings mutually exclusive.
- [Version URLs](https://developers.cloudflare.com/workers/versions-and-deployments/version-urls/): Worker с DO не получает Version URL.
- [DO code updates](https://developers.cloudflare.com/durable-objects/deployments/durable-objects-code-updates/): compatibility and best-effort reset strategy.
- [Rollback](https://developers.cloudflare.com/workers/versions-and-deployments/rollbacks/): only recent retained version, unchanged storage, lifecycle restrictions.
- [Pages limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits): soft limits and 429 possible; source-only site remains educational.
- [Bot API](https://core.telegram.org/bots/api), [FAQ](https://core.telegram.org/bots/faq): webhook and polling mutually exclusive, queue metadata not proof of actual reply.

Это архитектурное решение и последовательность приёмки, не выполненная реализация U01–U06. Не менять production на основании данного документа.

## Первый live update теперь обязателен для устранения дефекта

12.12.2026 owner reports feed button not opening; /start and /help work but appear alike. This is a product regression blocker, no longer merely future content maintenance. Exact reviewed UX delta: bot/command-core.mjs (web_app ?view=feed, differentiated help); portal/app.mjs (allowlisted query to #feed); tests/docs/CI only, no DO schema, secrets, wrangler changes. Current active deployment remains caa18ae1-18ae-4336-b46a-79b1aba2297d and enabled UUID 2362c7f6-3841-4282-8596-e157ed51a508. New module digest must be independently measured and accepted only after tested upload/deployment. Existing gate intentionally refuses changed module. Do not merge a fake release or relax exact source admission. Need reviewed staged version upload/activation procedure preserving main-only secret boundary; if source is a PR artifact, separate explicit owner authorization and trusted-main verifier (never run untrusted PR code with credentials), or a reviewed pre-publication main strategy with release gate. No mutation until resolved.

## U03 pure implementation (candidate)

Exact offline bundle evidence: CI 49025050165/job150795509559, workerd PASS, actual post-workerd candidate SHA-256 `b1dc907289a86e99d3b366801426d327a9fe8e5c144131e8cf5e6cd697f49d06` from `d75005a9d7124579a621e4f3a56041863629f3b1`; old digest gate refused as intended. New scripts/maximus_live_stage.py is pure injected staging contract; exact old enabled UUID, old trial deployment and window, exact initial/old inventory, full registered Telegram route/profile, active namespace, one deploy=false upload with three exact inherit bindings, independent new module/namespace/runtime readback and unchanged old deployment. On uncertainty REVIEW; no retry or Telegram mutation. Five mock tests. No production CLI or credentials. Candidate source/digest is offline evidence only, not deployed pin. Next: trusted main-only prepublication admission (exact main push CI and explicit owner approval, no PR code with credentials), separate activation and final user acceptance; release publication must remain independently blocked until actual evidence. Current 0.1.99 exact main and existing tag not changed.

## U02 admission and release publication separation

Draft candidate 0.2.0 verifies exact candidate SHA-256, not old deployed equality. Separate maintenance approval gate refuses v0.2.0 tag/publication until a dedicated exact main owner approval workflow checks actual stage/activation/readback and owner acceptance. Workflow implementation and trusted prepublication main admission (0.2.0, exact three push CI, exact predecessor v0.1.99, release tag not yet present) still pending; no merge, tag, or production mutation. The old mutation gates are unchanged. This resolves the design conflict between requiring a final tag for rollout and withholding final release until rollout is accepted.

## U02/U03 — protected entrypoint

Added main-only MAXIMUS live stage workflow, explicit owner first-run confirmation, exact prepublication 0.2.0 parent v0.1.99, current main/tag absence, three exact push CI, protected runtime/storage blob equality and rebuild digest. No PR code with credentials, no change to environment settings, no webhook secret passed to stage, exact registered profile via read-only Bot API. Only one deploy=false upload; stage proof does not authorize activation. Workflow is draft only; no dispatch until activation and publication acceptance entrypoints reviewed and exact main candidate admitted. Cloudflare default DO code update strategy deferred up to 300 seconds, no forced reset; require user retest after propagation. Sources: https://developers.cloudflare.com/api/workers/versions/methods/create/ and https://developers.cloudflare.com/durable-objects/deployments/durable-objects-code-updates/.

U04 draft workflow: verifies exact owner successful stage run on the same SHA, job and step timestamps, unique new version creation in that window, exact candidate digest and preserved bindings, existing Telegram route and old deployment before the sole activation write. Transport checks expected old deployment ID and UUID at its actual POST boundary. Independent list/detail/list and probes after switch. No live action yet; first activation only, ambiguous outcome REVIEW, no retry. Acceptance workflow remains separate.

U06 draft release acceptance: no writes; exact owner dispatch and same source, successful stage and activation chronology, wait for at least 300 seconds after successful activation step before acceptance (default DO deferral, not a global convergence guarantee), exact retained module/namespace/deployment and Telegram route, public portal byte verification and independent full Telegram configuration check. Owner explicitly attests fresh commands/feed/Mini App/PC-off, scope and privacy review; RF network result recorded as tested or not verified. Live event forms and generic automatic update are not claimed. No approval run yet; publication gate awaits actual success.

Publication note exists only in draft branch; separate exact owner acceptance remains mandatory. Maintenance reports WAIT rather than attempting an unapproved tag/release. No cloud changes; do not activate from a PR or use a tag to bypass the gate.

## U01 — первый offline source screen (0.2.2 candidate)

Accepted baseline f7ae11f0a916d169c7cacb85ae5fd2d8d8dcdfe7. Проверяются точные commits и ancestry, regular 100644 Git blobs, неизменность десяти защищённых входов, content.mjs кроме точной декларации VERSION; events.json только проверяется как массив, фиксируется SHA-256. Это не проверка разрешения публикации, семантики события, полного транзитивного графа сборки, deployment или активной версии. Дальше: owner event provenance, pinned rebuild обоих SHA и manifest; затем U02. Никаких секретов, сетевых вызовов или Cloudflare writes. Git docs https://git-scm.com/docs/git-ls-tree ; Wrangler https://developers.cloudflare.com/workers/wrangler/bundling/ ; GitHub https://docs.github.com/en/actions/reference/security/secure-use .

## U01 — разделение зависимостей (0.2.4 candidate)

Существующий event-schedule.mjs извлечён из content.mjs без изменения функций; publications.mjs содержит прежний реестр, content.mjs сохраняет публичные exports, MAXIMUS импортирует только чистый модуль расписания. Versioned publications import и публичная сверка включены. Изменение bot/command-core.mjs означает, что исходный 0.2.0 scope guard должен отказать; не расширять его для обхода. Для перехода требуется отдельная проверка эквивалентности старого и нового bundle/behavior, точный новый reviewed baseline и защищённая приёмка. До этого deployment запрещён. Wrangler dry-run https://developers.cloudflare.com/workers/wrangler/bundling/ ; граф ES modules https://developer.mozilla.org/en-US/docs/Web/JavaScript/Guide/Modules/Module_graph .
