# Проблемы и решения

Единый накопительный журнал инженерных проблем. Обновлять запись по стабильному ID; не копировать сюда сырые логи, приватные пути, секреты или всю историю Git. Статус исправления только по фактическим доказательствам. Ссылки на источники предпочтительнее дублирования.

## P-001 — защищённый облачный сценарий зависит от точного main

- Обнаружено: 16.12.2026, MAXIMUS / CI.
- Проблема: независимый PR #252 меняет 16 workflow-файлов (18 pins), включая одноразовую U06; его успешный PR CI не разрешает менять main во время readback.
- Причина: admission требует точного SHA, версии, тега и единственного запуска; изменение main нарушает проверяемую границу.
- Решение: удержать merge, независимо сверять run/jobs/tag/refs по GitHub API; PR CI 3/3 PASS, readback U06 ожидает отдельного подтверждения владельца. Слияние и повторная проверка только после U06.
- Доказательства: https://github.com/TalonSQU/21percent/issues/211#issuecomment-7761192651 ; https://github.com/TalonSQU/21percent/pull/252#issuecomment-7761234651 ; https://github.com/TalonSQU/21percent/actions/runs/49733404368 .
- Статус: DONE для U06 freeze: run 49733404368 / jobs 153204636277, 153205086805 SUCCESS, `MIGRATION_ACCEPTANCE_READBACK_VERIFIED` в 06:40:17Z. RF_NO_VPN_NOT_VERIFIED; дальнейший content rollout отдельно. Экономия времени не измерена.

## P-002 — сохранность незавершённого кандидата при очистке веток

- Обнаружено: 15.12.2026, Git.
- Проблема: #251 закрыт без merge, уникальные 15 коммитов и 22 файла нельзя удалять без сохранения.
- Решение: владелец выполнил атомарную архивацию и удаление ветки с точным lease; ref `archive/maximus-event-delta-2026-12-15` проверен на SHA `3a56b4b65bd2d16f1e8f813d45fea0f18c8d48bf`. Кандидат CI 3/3 PASS; восстановление после U06. Не считать архивацию интеграцией.
- Доказательство: https://github.com/TalonSQU/21percent/issues/211#issuecomment-7746473766 .
- Статус: DONE для удалённого Git closeout; физический размер локальной копии не измерен.

## P-003 — отсутствовал явный контроль новых объектов в корне

- Обнаружено: 16.12.2026. Существующий bounded resource inventory классифицирует файлы, но не отделяет неизвестные корневые объекты; проверка репозитория не ограничивала верхний уровень.
- Baseline exact main 0.2.22: 385 Git blobs, 8 841 812 логических байт, 14 корневых файлов, 13 каталогов; прямой Git tree API recursive, truncated=false. Это не физический диск или история Git.
- Решение в кандидате: единый контракт допустимых путей в существующем inventory, early failure в quality, проверка изолированного восстановления, агрегаты без локальных имён, тесты отрицательных случаев. Никакого удаления или нового workflow.
- Первичные источники: https://git-scm.com/docs/git-ls-files ; https://docs.python.org/3/library/os.html .
- Проверка: exact PR CI и clean recovery; физический Windows scan отдельно NOT_RUN (GitHub-only). Статус: integrated 0.2.24 `da98e1ae0e3eba163f810be19ef77afe8de73f71`, exact PR CI 3/3 PASS; main CI/tag отдельно.

## P-004 — принудительно добавленные ignored-файлы внутри разрешённых каталогов

- Обнаружено: 16.12.2026 при review root gate. Допустимый верхний каталог сам по себе не защищает от добавления кеша/локальных данных через force-add.
- Решение в кандидате: ранний `git ls-files -c -i -z --exclude-from=.gitignore`, единый счётчик без вывода путей, проверка clean recovery и fixture реального Git-индекса с исключением `.env.example` и локальным info/exclude. Никакого изменения `.gitignore` или автоматического удаления.
- Источник: https://git-scm.com/docs/git-ls-files . Статус: integrated 0.2.24, exact PR CI 3/3 PASS; main CI/tag отдельно.

## P-005 — граница VERSION отключает расширенный migration CI

- Обнаружено: 16.12.2026 при подготовке следующей микроверсии. В main 0.2.22 runtime использует закрытый перечень версий; при 0.2.23 прежний расширенный блок перестанет выполняться.
- Решение: до повышения VERSION интегрировать постоянный bounded release profile из сохранённого #251, независимый от номера VERSION; exact registry, source и module digest, повторная сборка при content delta. Не заменять прежние исторические проверки и не сливать PR в обход новых gates.
- Статус: DONE для bounded restored/event-236 profile: main 0.2.23 a852d824b8d662db5bb03d9e91b7469e31efa53a, exact main CI/Pages/maintenance/tag PASS, runtime 49750422832 SUCCESS. Дальнейшие content updates требуют review профиля; cloud rollout отдельно. См. #251 и #211.


## P-006 — накопление воспроизводимых QA-архивов

- Обнаружено: 16.12.2026. Полная пагинация 375 уникальных доступных artifacts, 16 818 807 824 B по size_in_bytes, expired=0; 364 portal-visual-qa — 16 816 524 773 B, из них 224 не-main head — 10 185 886 087 B. Классификация не доказывает фактический billing, PR success или право удаления.
- Причина: одинаковый retention 14 дней независимо от класса evidence. Дополнительная проблема: округление процента отличия может скрыть единичный изменённый пиксель.
- Решение в кандидате: 3 дня только для complete exact RGB-identical non-draft same-repo PR с success; остальные 14 дней. Сохранены все проверки и файлы, label удержания, отдельные cloud/source/build artifacts не изменены. Без удаления существующих ZIP, новых прав или workflow.
- Доказательство: https://github.com/TalonSQU/21percent/pull/253#issuecomment-7763856925 . Проверить exact CI, реальные expires_at и byte-days. Статус REVIEW, экономия не измерена.
