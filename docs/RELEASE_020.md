# Релиз 0.2.0 — подготовка и контроль готовности

Поручение владельца 12.12.2026. [RELEASE-020 #223](https://github.com/TalonSQU/21percent/issues/223), [EVENTS-01 #206](https://github.com/TalonSQU/21percent/issues/206), [MAXIMUS-CLOUD-01 #211](https://github.com/TalonSQU/21percent/issues/211).

Статус: **IN_PROGRESS / publication BLOCKED**. Это контрольный документ, не release notes и не разрешение на повышение VERSION в main. Файл releases/v0.2.0.md отсутствует до фактической приёмки. Не публиковать тег или релиз вручную.

## Доказательства на дату подготовки

| Критерий | Состояние / доказательства |
| --- | --- |
| Принятый SIGNAL ROOM | DONE, #193; desktop/mobile/Telegram, обе темы; регрессия цифрового рубля 0.0.34 и offline отдельно на финальном CI |
| Cloudflare trial | PASS: activation recovery 49007311037, rollback recovery 49013313134, reactivation 49014104702; original failed runs remain FAILED |
| Main 0.1.98 | exact commit 7f3f4cdd4de57247e7a851f974fc86f5e3d296f2; quality 49009857846, public 49009857847, runtime 49009857910, tag PASS |
| 0.1.99 | #220 integrated; candidate exact CI 49014469302/49014469412/49014469293 PASS, 92/92 pixels identical; main 8bd830888cb0c0a6005f85845652fc3225a459b1, tree 2a9b8640209bbf682439bae310a259445ea0c96b, main push CI 49015388425/49015388427/49015388464 and exact v0.1.99 tag PASS |
| Actual Telegram registration and independent readback | Registration PASS: 49023376669/attempt1/run_number1/job150790224931, REGISTERED, queue=0 snapshot, 20:39:35 UTC 12.12.2026; independent readback WAITING |
| Real delivery, owner PC off, Russia without VPN | WAITING; C04 separate |
| Event forms | WAITING, E01/E03 live form and artifact; no fictitious event |
| Safe repeatable future Worker content update | REVIEW; initial rollout pins exact source/digest, not a general lifecycle |
| Documentation | Cloud-first runbook prepared; actual registration recorded, user acceptance and privacy review remain WAITING. Embedded registry unchanged. |
| Release immutability | UNKNOWN for future releases; existing v0.1.0 immutable=false. Owner settings check |
| Existing release | v0.1.0 id 467551621, published, source-only; preserve history |

## R01–R09

Detailed checklist and sources: #223. Require exact main/tag/CI and actual registration with independent readback; owner attests real /start, /help, upcoming event/feed and both Mini App entrypoints with PC off. Real forms must not fabricate or publish unapproved events. Verify embedded JSON source compatibility and explicitly resolve scope of future Worker update before release. Verify public Pages bytes and version, both themes, responsive navigation and preserved accepted references. Keep ARENA/ZION planned, MATRIX and OASIS educational/partial; no real trading or guaranteed returns, no false delivery guarantees. Keep #92 visible. No new service, paid plan, tokens in Git, or unsupported claim.

## Автоматические ворота

Existing maintenance publishes patch=0 after reviewed note, exact quality/public PASS and no open PRs, and creates annotated tag only from exact current main. Hardened for 0.2.0 and later: exact successful MAXIMUS runtime push CI is required both before new annotated tag and before release creation, not merely a PR run. Scoped workflow results must also match repository, path, status and positive run ID; fallback requires matching list and direct run evidence. Historical v0.1.0 predates runtime workflow and keeps its existing verification semantics. Four added synthetic tests. Real C04/E01/E03 evidence and release note authorization are separate human gates, not inferred from CI.

Before final merge: version files and changelog, reviewed release notes ONLY after all required acceptance or explicitly approved scope exceptions. After final merge: exact main runtime/quality/public/Pages, maintenance, complete tag inventory, no open PRs, annotated tag target, release record and notes, immutable/latest if approved. If any gate fails do not force or overwrite; record REVIEW and diagnose. Versioning remains 0.1.99 → 0.2.0. Draft preparation may not be merged as a versionless change during protected registration.

## Первичные источники

- [SemVer](https://semver.org/): 0.y.z is initial development, not stability 1.0.
- [GitHub immutable releases](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases), [managing releases](https://docs.github.com/en/repositories/releasing-projects-on-github/managing-releases-in-a-repository), [integrity verification](https://docs.github.com/en/code-security/how-tos/secure-your-supply-chain/secure-your-dependencies/verify-release-integrity). Do not alter published assets/tags. Existing source-only release needs no invented binaries. If assets are later required, draft first, attach and verify all, then publish; existing create-only automation is not an asset pipeline.
- [GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site), [issue forms](https://docs.github.com/en/communities/using-templates-to-encourage-useful-issues-and-pull-requests/syntax-for-issue-forms), [workflow artifacts](https://docs.github.com/en/actions/concepts/workflows-and-actions/workflow-artifacts): distinguish actual deployment/form/retained evidence from synthetic CI.
- [Telegram Bot API](https://core.telegram.org/bots/api), [FAQ](https://core.telegram.org/bots/faq): no polling when webhook active, queue/error metadata alone does not prove delivery.
- [Cloudflare versions](https://developers.cloudflare.com/workers/versions-and-deployments/), [DO gradual deployments](https://developers.cloudflare.com/durable-objects/deployments/durable-object-gradual-deployments/), [limits](https://developers.cloudflare.com/workers/platform/limits/), [observability](https://developers.cloudflare.com/workers/observability/): version rollback does not roll back associated storage; version skew, quota and metrics are separate constraints.

## Publication status

Preparation synchronized with main 0.1.99; no VERSION change, no release-note file, no tag, no GitHub Release, no Cloudflare or Telegram mutation in this preparation. Open limitations: actual environment rules/immutable setting not accessible through connector, source-only public previous release mutable, actual live acceptance and scope decisions pending.

## Дополнительный контроль 12.12.2026

Добавлен offline bundle digest gate для 0.1.99 и 0.2.0: единственный регулярный ESM модуль из Wrangler dry-run должен совпасть с INITIAL_DIGEST фактически проверенного облачного модуля; source map не входит в контракт. Четыре синтетических теста. Это доказывает тождество собранного содержимого, не текущую production конфигурацию; protected readback обязателен отдельно. На следующих микроверсиях guard выводит NOT_FIRST_CLOUD_RELEASE, не заявляя эквивалентность. Если реестр/команды изменились до 0.2.0, gate блокирует релиз; нельзя подменять digest только ради зелёного CI. Требуется отдельный проверенный content rollout. Полный lifecycle будущих обновлений оставлен отдельной задачей/решением владельца; не внедрять второй deployment до пользовательской приёмки текущего. Обновлена docs/TELEGRAM.md: cloud-first runbook, исторический polling, владелец, Free limits, инцидент и границы доказательства. Settings → General → Releases → Enable release immutability действует только на будущие релизы ([GitHub](https://docs.github.com/en/code-security/how-tos/secure-your-supply-chain/establish-provenance-and-integrity/prevent-release-changes)); прошлый v0.1.0 не изменять.

## 12.12.2026 — readback после выпуска и владельческая приёмка

Main 0.1.99 8bd830888cb0c0a6005f85845652fc3225a459b1, quality/public/runtime 49015388425/49015388427/49015388464 и exact tag PASS. Previous #224 head e40939793e3e1f2fa287da43cc6e8253357b5058 CI 49016243804/49016243786/49016243890 PASS; verified real rebuilt module REVIEWED_CLOUD_MODULE_MATCH, synthetic tests 4/4. На момент исследования регистрация ещё не обнаружена. Выявлен дефект будущего release: общий gate принимает только lightweight tag, а v0.2.0 — annotated. Добавлен отдельный gate-readback исключительно для canonical protected readback workflow, exact annotated tag object → commit, nonempty annotation, same ref/main after CI; прежний mutation gate не изменяет правило lightweight tag. Четыре новых synthetic tests. Источники: [Git refs](https://docs.github.com/en/rest/git/refs), [Git tags](https://docs.github.com/en/rest/git/tags). План владельческой приёмки, draft release wording и privacy review: [RELEASE_020_ACCEPTANCE.md](RELEASE_020_ACCEPTANCE.md). Не утверждать правовое соответствие, пока владелец не подтвердил применимость политики и канал запросов. Реальный release note всё ещё не создан.

## Фактическое подключение 12.12.2026

[Registration run 49023376669](https://github.com/TalonSQU/21percent/actions/runs/49023376669) on exact main 0.1.99, run_number=1, attempt=1. Gate job 150790068320 PASS: 18+8+19 tests, MAXIMUS_REGISTRATION_ADMISSION_PASS 20:38:09.9937466Z. Registration job 150790224931 PASS; protected step 20:38:20–20:39:35 UTC, result at 20:39:35.0397152Z: `REGISTERED`, `REAL_DELIVERY_NOT_VERIFIED`, `write_attempted:true`, `pending_update_count:0`. Do not dispatch registration again. R02 independent readback and C04 owner delivery remain WAITING. #224 predecessor 02fa6228e4962765a037d15b8c5790632f897e03 exact quality/public/runtime 49020077275/49020077453/49020077289 PASS, visual job 150779340975, 92/92 pixels identical. Final candidate still requires own CI. R05 decision proposed: staged version updates with exact inherited bindings and unchanged DO lifecycle, no runtime remote registry fetch. Detailed design in MAXIMUS_CONTENT_UPDATE.md; future real rollout not claimed, explicit scope decision still needed. No final release note or VERSION change.

## Пользовательская приёмка — выявлен дефект (12.12.2026)

Independent readback 49024172745 (gate 150792660639/readback 150792717916 PASS), 20:45:57.4616811Z `REGISTERED_CONFIGURATION_VERIFIED`: route/identity/configuration verified, message_only=true, max_connections=1, queue=0 snapshot, both error flags=false, write_attempted=false. Владелец подтвердил фактическую работу /start, /help и остальных функций, но «Лента клуба» не открывается и команды воспринимаются одинаковыми. C04 PARTIAL, release BLOCKED. PC off / RF without VPN не подтверждены. Код до исправления: ordinary URL button #feed, оба ответа содержат полный анонс, хотя начало различается. Выбран web_app URL `?view=feed` (same origin), app consumes allowlisted query using real navigation to #feed; help gives clear instructions + compact event link, start keeps full announcement. Existing #feed links unchanged. Не утверждать, что Telegram удаляет обычный fragment: точная клиентская причина не установлена. Added browser and workerd tests. New candidate digest intentionally fails old cloud gate until actual staged enabled rollout; move workerd tests before digest gate. No production mutation. Do not retry webhook registration. A safe candidate source admission must be resolved separately before upload; existing main/tag gate cannot accept unmerged candidate, and 0.2.0 cannot be published merely to enable deployment.

New candidate 49025050165 runtime: synthetic and bundled workerd PASS; final digest gate refused by design (new SHA-256 b1dc907289a86e99d3b366801426d327a9fe8e5c144131e8cf5e6cd697f49d06). Added pure U03 first enabled update contract and tests, no production entrypoint. Existing release gate remains fail-closed. A separate main-only prepublication admission with exact source and independently blocked publication is necessary to avoid circular tag/rollout requirements; no unreviewed PR execution with secrets. See MAXIMUS_CONTENT_UPDATE.md.
