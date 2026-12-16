# Текущее состояние и цель

Актуализация: 16.12.2026. Источники фактов — GitHub refs, CI и решения владельца. Проверять актуальность перед каждой интеграцией.

## Активная цель MAXIMUS-CLOUD-01

**U06 DONE (read-only + owner attestation).** [Run 49733404368](https://github.com/TalonSQU/21percent/actions/runs/49733404368), exact 0.2.22 `936e6371ff8f67a1c667952d210562636115b0cb`, attempt 1, jobs 153204636277/153205086805 SUCCESS. Approval TalonSQU / maximus-readonly. Readback 06:40:17Z: `MIGRATION_ACCEPTANCE_READBACK_VERIFIED`, active UUID `6468cf6c-a3d0-4727-aa57-e5bdb1dcecca`, deployment `bbe73f86-1c06-4238-9ba3-cf6598804ab2`, module SHA256 `33d87ab13087e8eee0e4c18ecdc2289f7290f166aa4971036edd6086788f3366`. Namespace/webhook и owner real test/PC-off подтверждены; RF_NO_VPN_NOT_VERIFIED, независимая доставка, глобальная сходимость и production SQLite не доказаны. Cloud deployment writes false. [#211](https://github.com/TalonSQU/21percent/issues/211#issuecomment-7761782539). Исторические mutation workflows не запускать повторно.

**0.2.23 — #251 merged.** Восстановлены точные offline-контракты первого content delta из сохранённого тега `archive/maximus-event-delta-2026-12-15` (HEAD `3a56b4b65bd2d16f1e8f813d45fea0f18c8d48bf`, 15 commits, 22 files, historical CI 3/3 PASS). Exact candidate 3/3 PASS, squash main `a852d824b8d662db5bb03d9e91b7469e31efa53a`; main CI/Pages/maintenance/tag PASS. Registry без изменений. Постоянный runtime release profile restored/event-236 независимо от VERSION обязателен: прежний migration-specific блок заканчивается на 0.2.22. Не выдавать offline gate за разрешение deployment.

### Очередь и критерии

| ID | Статус | Условие |
| --- | --- | --- |
| #211 C01/C03 | DONE | Первый облачный запуск, проверенная архитектура и ограниченный доступ |
| #211 C02/C04 | IN_PROGRESS | Защищённый content rollout, независимый readback, реальный owner test и RF без VPN по исходному критерию |
| #236 | IN_PROGRESS | Свежая owner source, exact registry/HTML, согласованная публикация и синхронизация Worker. Материалы axentor уже в библиотеке |
| #206 | IN_PROGRESS | E02 DONE, живой анонс/итог, согласованная синхронизация и внешняя приёмка отдельно |
| #248 | WAITING | После #211: проверенные публичные проекты, компактный блок, static/JS parity и визуальная проверка |
| #249 | WAITING | Приватные агрегированные метрики без новых трекеров до правовой и технической проверки |
| #253 | DONE | 0.2.24 `da98e1ae0e3eba163f810be19ef77afe8de73f71`, exact CI/Pages/maintenance/tag PASS |
| #252 / #254 | REVIEW | 0.2.25 merged `eab47bb3ab28fa13dd4b2cf79d9c0e998a435166`; PR CI 4/4 PASS; 16 workflow blobs идентичны #252; Dependabot сам закрыл #252 и удалил ветку. Main/tag отдельно |
| #255 | REVIEW | 0.2.26 candidate: restricted staging transport, synthetic fixtures, no provider calls; protected caller ещё требуется |

### Следующие действия

1. #251/#253 merged, exact main CI/Pages/maintenance/tag PASS; registry и production Worker не изменены.
2. #254 merged, #252 auto-closed: exact main CI/tag, #255 синхронизирован, exact CI до интеграции 0.2.26.
3. #236: повторно проверить владельческую заявку, ZIP/receipt или новый проверенный источник. Старые артефакты имеют сроки хранения; постоянный CI от них не зависит. Исторический source run 49546373921, build 49547353154, runtime 49595181069; точные digest и границы в [MAXIMUS_CONTENT_UPDATE.md](docs/MAXIMUS_CONTENT_UPDATE.md). До записи Worker нужен отдельный protected caller/transport, отдельные approvals, exact candidate CI/tag/build, previous-deployment guard, no retry и независимый readback. Не использовать one-shot migration workflows.
4. После #211 переходить к #248/#206/#249; не закрывать незавершённые критерии.

## Инварианты и восстановление

- GitHub-only; локальная копия, физическое место, процессы и worktree не проверены. Fast-forward только после exact main CI/tag; без уничтожения локальных данных.
- Сохранить принятую SIGNAL ROOM, компактный первый экран, обе темы, мобильный Mini App, эталоны дизайна, ссылки и цифровой рубль 0.0.34 (включая автономный HTML и общий style.css).
- История: [предыдущий полный checkpoint 0.2.22](https://github.com/TalonSQU/21percent/blob/936e6371ff8f67a1c667952d210562636115b0cb/PROJECT_STATE.md), [CHANGELOG](CHANGELOG.md), [ROADMAP](ROADMAP.md), [benchmark](benchmarks/README.md), [правила](AGENTS.md). Сохранять историю через Git и Issues; не дублировать её в рабочем checkpoint.
- Перед работой сверять main, VERSION, refs, открытые PR/Issues и CI. Один активный goal, максимум две независимые линии, защищённый main, squash merge, точная микроверсия.
