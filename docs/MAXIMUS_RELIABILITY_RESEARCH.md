# MAXIMUS — исследование надёжности и приёмки

Дата проверки первичных источников: 12.12.2026. Scope: C03/C04 #211, current main 0.1.98, draft #220. No new deployment or registration.

## R01 — Cloudflare deployment

Источники: [Create](https://developers.cloudflare.com/api/workers/deployments/methods/create/), [Get](https://developers.cloudflare.com/api/workers/deployments/methods/get/), [versions/deployments](https://developers.cloudflare.com/workers/versions-and-deployments/), [rollbacks](https://developers.cloudflare.com/workers/versions-and-deployments/rollbacks/).

Факт документации: создание deployment и создание version различаются; документированный create response содержит ID, source, strategy, versions. Фактический журнал rollback 49008057767: success=1 result_object=1 id_valid=1 strategy_exact=0 versions_exact=0. Точные значения/наличие несовпавших полей не установлены. Cloudflare описывает временное расхождение версий между сетевыми точками и ограничения rollback (ресурсы и их данные не откатываются автоматически; миграции DO ограничивают rollback). 0.1.98 уже требует новый UUID и canonical list/detail/list. Не повторять POST при неопределённости; force запрещён. Следующий шаг: read-only rollback recovery, затем отдельная успешная reactivation; не объявлять глобальную сходимость по одной точке HTTP-проверки.

## R02 — Telegram transport

Источник: [Bot API](https://core.telegram.org/bots/api), [FAQ](https://core.telegram.org/bots/faq).

Факт документации: Telegram хранит обновления не дольше 24 часов, повторяет доставку при не-2xx, не раскрывает точный график попыток. allowed_updates не распространяется ретроактивно на созданные до регистрации обновления. getWebhookInfo не раскрывает secret_token; очередь и отметки ошибок не доказывают получение ответа пользователем. max_connections=1 уменьшает конкуренцию, не гарантирует доставку ровно один раз. Код фиксирует точный URL, message-only, secret header, drop_pending_updates=false и запрещает автоматический повтор setWebhook. Проверка 403/400 подтверждает поведение Worker с синтетическими запросами, не фактическую доставку Telegram.

## R03 — SQLite Durable Object и неопределённая отправка

Источники: [Rules of Durable Objects](https://developers.cloudflare.com/durable-objects/best-practices/rules-of-durable-objects/), [05.11.2026 automatic retries changelog](https://developers.cloudflare.com/changelog/post/2026-11-05-durable-objects-automatic-retries/), [automatic retries](https://developers.cloudflare.com/durable-objects/best-practices/automatic-retries/), [error handling](https://developers.cloudflare.com/durable-objects/best-practices/error-handling/), [alarm semantics](https://developers.cloudflare.com/durable-objects/api/base/).

Факт кода: transactionSync фиксирует claim update_id, storage.sync завершает запись до sendMessage; state sent/uncertain, 48 h retention (2 x 24 h). При сетевой ошибке попытка остаётся uncertain и повторное обновление подтверждается без второй отправки. Хранятся ID обновления, timestamp и статус, без текста и chat ID. Гарантия только at-most-one application send attempt на update_id в пределах удержания записи, не exactly-once delivery. Если процесс остановится между claim и send, ответ может отсутствовать; если Telegram получил отправку, а подтверждение потеряно, повтор создал бы риск дубля. Внешний sendMessage не включается в SQLite transaction. Новые runtime retries не оправдывают ручные дополнительные повторы. Не добавлять retryable() или автоматический resend. Alarm cleanup идемпотентен по cutoff; гарантии физического удаления строго в 48 h при сбоях нет (очистка также на следующем claim).

Внедрено: расширение существующего bundled workerd теста, только synthetic service: старый callback, неоднозначный HTTP 502 после приёма outbound, concurrent duplicates, restart, invalid 2xx acknowledgement, новый update. Это проверяет именно текущий bundle, но не реальный отказ сети Telegram. Worker source, wrangler config, SQLite schema, lockfile и staged digest оставлены без изменений.

## R04 — безопасность GitHub

Источники: [deployment control](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/control-deployments), [concurrency](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency), [delete workflow run](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/delete-a-workflow-run), [workflow run REST](https://docs.github.com/en/rest/actions/workflow-runs).

Факт: environment может ограничивать ветки/допуск, concurrency сериализует операции только в заданной группе, история workflow удаляема пользователем с write access. Нельзя считать историю неуничтожимой одноразовой блокировкой или группу защитой от прямых внешних вызовов. Реальные environment protection rules через доступный connector не удалось прочитать; не утверждаем наличие required reviewer. Рекомендация: не удалять историю регистрации, не выполнять ручные Cloudflare/Telegram writes параллельно, проверить branch protection main и доступ к environment. Для будущего live cutover — отдельный persistent write intent (не внутри текущего Worker до завершения trial), оценить durable release evidence и ограничение Actions write. Не менять существующие токены/права без согласования.

## R05 — эксплуатация и мониторинг

Источники: [metrics](https://developers.cloudflare.com/workers/observability/metrics-and-analytics/), [Workers Logs](https://developers.cloudflare.com/workers/observability/logs/workers-logs/), [Issues](https://developers.cloudflare.com/workers/observability/issues/).

Факт кода: observability.enabled=false, send failures подавляются до 200 с фиксированным предупреждением. HTTP 200 и нулевая очередь могут сосуществовать с потерянным ответом. Включение постоянных logs меняет версию и может записывать invocation metadata; не включать в текущий trial. Рекомендуется после C04 отдельно оценить privacy-safe агрегированные счётчики attempted/sent/uncertain/duplicate, время последнего успешного ответа, возраст pending queue (если доступен), threshold на ошибки; не сохранять chat ID, текст, token, secret, raw request. Для текущей приёмки пользователь в приватном чате подтверждает один корректный ответ на /start, актуальную ссылку и Mini App, затем запускает независимый readback. До этого real_delivery_verified=false.

## Итог и ограничения

READY: rollback recovery после exact main/tag/CI. WAITING: actual rollback recovery, reactivation. BLOCKED: registration пока TRIAL_RECORD=None. RESEARCH_ONLY: persistent intent, multi-location convergence, live rollback after registration, observability and data minimization. Не заявлять, что все проблемы решены или что тесты доказывают production delivery; exact CI нового commit требуется. Источники — официальная документация и changelog, не независимый эксперимент на production.

## R06 — дополнительная защита первого запуска

[GitHub variables reference](https://docs.github.com/en/actions/reference/workflows-and-actions/variables): run_number начинается с 1 и увеличивается с каждым новым запуском конкретного workflow, run_attempt начинается с 1 и увеличивается при rerun. [Deleting a workflow run](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/delete-a-workflow-run): completed runs may be deleted by write-authorized users. Усиление: обязательны номер запуска 1 и номер попытки 1, сверка environment/REST list/detail, прежняя проверка полной доступной истории. Это защита в рамках текущей identity workflow, а не доказательство неизменяемого журнала. Не удалять или пересоздавать workflow, не обнулять историю. [Concurrency](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency): pending runs могут заменяться; не ставить несколько мутаций в очередь, проверять каждую отдельно. Новые runtime retries DO от 05.11.2026: default does not execute an already-received method twice, unless marked retryable; HTTP 500 responses are not retried by that mechanism ([automatic retries](https://developers.cloudflare.com/durable-objects/best-practices/automatic-retries/)). Существующий Worker не изменён.
