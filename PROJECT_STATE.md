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
| #252 / #254 | DONE | 0.2.25 exact main/tag/Pages/maintenance PASS; Dependabot auto-closed, 16 workflow blobs identical |

| #255 | DONE | 0.2.26 exact main/tag/Pages/maintenance PASS, restricted transport |
| #256 | REVIEW | 0.2.27 merged `85be9b016272ad0d59d42598c853d7425e728722`; actual read-only preparation 49782543403 SUCCESS, artifact 16992471109 independently rehashed; main/tag separately |
| #257 | DONE | 0.2.28 main `cfcafeb23e6383810b33fe6445b1c6b51b31a42c`, exact CI/tag/maintenance PASS; registry unchanged |
| #258 | REVIEW | 0.2.29 merged `6f3b595a623d3b4c42fd9b6e8e59e6aa8e5e2faa`, PR CI 3/3 PASS, main/tag отдельно |
| 0.2.30 | REVIEW | Exact approved #236 registry/HTML; согласованная публикация, кандидат CI, последующий stage/activation/readback отдельно |

### Следующие действия

1. #251/#253 merged, exact main CI/Pages/maintenance/tag PASS; registry и production Worker не изменены.
2. #254/#252/#255 DONE. #256 merged, actual read-only preparation PASS; exact main/tag separately. #257 DONE; не запускать stage/activation/rollback до согласованного content release и успешного exact CI/tag.
3. #236: actual source receipt 16734583258 и owner issue повторно сверены, exact prepared registry/HTML включены в кандидат 0.2.30; основной источник действителен до 21.12.2026 09:29:15 UTC. После exact CI/main/tag и публикации на Pages — отдельные защищённые stage и activation на том же SHA с approvals; при неопределённости REVIEW, не повторять POST. Не менять main или #236 до завершения live rollout и окна rollback. Не использовать one-shot migration workflows.
4. После #211 переходить к #248/#206/#249; не закрывать незавершённые критерии.

## Инварианты и восстановление

- GitHub-only; локальная копия, физическое место, процессы и worktree не проверены. Fast-forward только после exact main CI/tag; без уничтожения локальных данных.
- Сохранить принятую SIGNAL ROOM, компактный первый экран, обе темы, мобильный Mini App, эталоны дизайна, ссылки и цифровой рубль 0.0.34 (включая автономный HTML и общий style.css).
- История: [предыдущий полный checkpoint 0.2.22](https://github.com/TalonSQU/21percent/blob/936e6371ff8f67a1c667952d210562636115b0cb/PROJECT_STATE.md), [CHANGELOG](CHANGELOG.md), [ROADMAP](ROADMAP.md), [benchmark](benchmarks/README.md), [правила](AGENTS.md). Сохранять историю через Git и Issues; не дублировать её в рабочем checkpoint.
- Перед работой сверять main, VERSION, refs, открытые PR/Issues и CI. Один активный goal, максимум две независимые линии, защищённый main, squash merge, точная микроверсия.
