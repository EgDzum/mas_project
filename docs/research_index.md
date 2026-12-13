# Индекс исследовательских материалов

[Обзор и установка](../README.md) · [HEL20](hel20_analysis/report.md) · [HEL5](hel5_analysis/report.md) · [Расписания и маршруты](hel20_analysis/trips.md)

## Как цитировать результаты

Основная единица сравнения — сценарий. Указывайте серию, условие, знаменатель и показатель. Для описания отдельного поведения добавьте ID сценария, архитектуру, номер повтора и `seq` из журнала. Архивная оценка относится к snapshot. Live Mode, диагностические запуски и пользовательские сессии интерфейса в таблицы не входят.

| Раздел научного отчёта | Первоисточник | Что проверять |
|---|---|---|
| Гипотеза, отклонения от паспорта | [HEL20, §§ 1–2](hel20_analysis/report.md), [регламент](hel20_protocol.md) | Критерий 16/20, вопросы Blackboard, ограничение на обобщение |
| Условия и достижимость | [Запросы](hel20_scenarios.md), [публичная часть](../data/benchmark/hel20.json), [профили](../evaluation/benchmark/hel20.json), [свидетели](../evaluation/benchmark/hel20_proof.json.gz), [код проверки](../benchmark/proof.py) | Исключение smoke, разделение публичной и скрытой информации |
| Данные | [Описание](helsinki_dataset.md), [manifest](../data/helsinki/snapshot/manifest.json), [точки доступа](../data/helsinki/routing_access.json) | Источники и дата снимка, расписания и ограничения |
| Архитектуры и контроль условий | [Заморозка](benchmark_architectures_freeze.json), [код](../src/architectures/), [промпты](../prompts/), [конфигурации](../configs/) | Использовать четыре записи configs из заморозки. Не выбирать конфигурацию по похожему имени |
| Общие механизмы | [Инструменты](../src/tools.py), [ресурсы](../src/runtime.py), [время](../src/temporal.py), [компилятор](../src/architectures/plan_compiler.py), [маршруты](../src/routing/) | Границы ответственности LLM и алгоритмов, физические запросы и логические вызовы |
| Валидность, персонализация, отбор | [Проверки](../src/checks/), [оценка](../src/evaluator_v2.py), [профили](../src/profiles_v2.py), [Парето](pareto_trips_v1.md), [отбор](../src/selection.py) | Различать строгую и условную проверку, нижнюю границу U, Q и публичные цели |
| Порядок запуска | [HEL20 JSON](../data/benchmark/hel20_protocol.json), [HEL20 код](../benchmark/hel20.py), [HEL5 JSON](../data/benchmark/hel5_protocol.json), [HEL5 код](../benchmark/hel5.py) | Порядок блоков, общие лимиты, специальные условия абляций |

## HEL20 · основной эксперимент

Коды W, S, M, B соответствуют Fixed Workflow, Single Agent, Simple MAS, Blackboard MAS. Ключ строки в [cases.csv](hel20_analysis/cases.csv) — номер сценария `i` и код `a`. При подсчёте долей сохраняйте все 20 строк на архитектуру. Для U и Q проверяйте, как обработаны отсутствующие планы.

| Вывод или вопрос | Таблица и поля | Иллюстрация или проверка |
|---|---|---|
| Выполнимость 12, 17, 13, 17 и успех 10, 9, 11, 14 из 20 | [cases](hel20_analysis/cases.csv) · суммы feasible и success, [сводка](hel20_analysis/summary.json) | [Доли и ДИ](hel20_analysis/success.svg), [сценарии](hel20_analysis/matrix.svg) |
| Перевес B над S по успеху +25 п.п. | [Парные эффекты](hel20_analysis/paired_effects.csv) · success, B-S, 7 побед, 3 поражения, 10 равенств | [Пары](hel20_analysis/paired.csv), 95% ДИ [−5, +55] п.п., p Holm = 1 |
| Качество сна, ожидания, питание, ходьба и полезность | [Планы](hel20_analysis/plans.csv) · rank, utility, upper, Q, night, wait, meals, walking | [График](hel20_analysis/quality.svg), [примеры](hel20_analysis/trips.md) |
| Почему мало альтернатив | [cases](hel20_analysis/cases.csv) · valid, signatures, front, dom, dup, final, div, setdiv, top | [Этапы отбора](hel20_analysis/funnel.svg). Проверенные варианты вне выдачи в успех не входят |
| Интерактивность | [Уточнения](hel20_analysis/questions.csv) · topic, reply, updated, before, after, schedules_after | HEL01, M, seq 160 — ответ о завтраке. Изменение информации и изменение выдачи измеряются отдельно |
| Исправления и остановки | [Правки](hel20_analysis/repairs.csv), [диагностика](hel20_analysis/diagnostics.csv), status и stop в cases | HEL01, S, seq 184 — edit_program, walking_limit. Проверяйте исход по дочерней версии |
| Координация и цена | [Роли](hel20_analysis/roles.csv), [cases](hel20_analysis/cases.csv) · seconds, llm_attempts, input_tokens, output_tokens, tool_attempts, reported_provider_cost_usd | [Отчёт](hel20_analysis/report.md) · суммарно 0,82422112 USD с неудачами. Считать по запускам, без повторного сложения расходов ролей |
| Независимая оценка | [Реестр 80 проверок](hel20_analysis/replay.csv), [анализ](hel20_analysis/analyze.py) | 2 536 записей маршрутов по хранилищам. Поле complete — SHA-256 файла complete.json |

## HEL5 · устойчивость и абляции

[Обоснование выборки и протокол](hel5_protocol.md) · [результаты](hel5_analysis/report.md) · [расчёты](hel5_analysis/analyze.py). Сценарии HEL03, HEL05, HEL12, HEL11, HEL19. В четырёх основных условиях r1 взят из HEL20. Q в колонке **a** означает отключение вопросов, V — отключение Verification Agent. В колонке **Q** измеряется практическое качество.

- [Наблюдения](hel5_analysis/observations.csv), [проверки](hel5_analysis/replay.csv) и [матрица](hel5_analysis/matrix.svg) — 90 условий с учётом повторов, 2 913 записей маршрутов. Двадцать исходных запусков с их маршрутами уже учтены в HEL20.
- [Сводка](hel5_analysis/summary.csv) — first=1 для всех повторов, first=2 для r2–3. Последовательности показывают успех (+), выполнимость ниже порога (0) и отсутствие выполнимой выдачи (−).
- [Эффекты](hel5_analysis/effects.csv) — сравнения B с Q и V по пяти парным средним, границы lo и hi, sign_p, чувствительность omit_min и omit_max. Нельзя считать 15 попыток независимыми сценариями.
- Детализация механизмов — [поездки](hel5_analysis/plans.csv), [вопросы](hel5_analysis/questions.csv), [роли](hel5_analysis/roles.csv), [исправления](hel5_analysis/repairs.csv), [остановки](hel5_analysis/diagnostics.csv), [сводные данные](hel5_analysis/analysis.json).

## Как найти конкретную трассу

В архиве откройте нужный каталог. Для HEL20 используйте `runs/hel20/final-v1/hel_test_01-blackboard/full/`. Для дополнительного повтора пример пути — `runs/hel5-v1/final/hel5-v1-hel_test_03-blackboard-r2/full/`. Замените ID и условие по реестру replay. Для r1 основных архитектур всегда используйте путь HEL20.

| Файлы в full/ | Содержание |
|---|---|
| manifest.json, complete.json | Условия, идентификаторы и контроль целостности |
| request.json, events.jsonl | Публичная задача, последовательность сообщений, вопросов и вызовов |
| candidates.json | Решения, версии, публикации, раскрытая информация |
| result.json, summary.json | Выдача, остановка, время и ресурсы |
| route_index.json, routes.sqlite | Связь между маршрутами и сохранёнными доказательствами |
| evaluation.json | Проверки, показатели и разбор вариантов |

## Комплектность

- Исследовательский тег `hel20-hel5-final-v1`, коммит `e939ba8`. Протоколы и материалы результатов сохранены отдельно от версии сдачи. Исходный HEL20 привязан к версии допуска из [benchmark/hel20.py](../benchmark/hel20.py).
- [Контрольные суммы](research_files.sha256) охватывают 341 файл, в том числе 24 файла промптов, исходный код, сценарии, конфигурации, snapshot, регламенты и аналитику. Это реестр рабочей копии при сдаче. Для контроля после распаковки выполните в корне PowerShell команду ниже. При полном совпадении вывода нет.
- Исходный архив вне Git — `HEL20-HEL5-hel20-hel5-final-v1.zip`, SHA-256 `865eba8a9520f9c7f2b42ad71f5d8999881aa28b4384ddd19ae29b1d29d4ac34`. В нём 4 854 маршрутные записи по 150 уникальным запускам и 1 545 файлов с учётом ARCHIVE_MANIFEST.json. При сдаче проверены CRC, сопоставление остальных 1 544 файлов с диском и хеши complete.json для обеих таблиц replay. Повторных обращений к моделям для этой сверки не требуется.

```powershell
Get-Content docs/research_files.sha256 | ForEach-Object { $hash, $path = $_ -split '  ', 2; if (!(Test-Path -LiteralPath $path) -or (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $hash) { $path } }
```

При расхождении после Git checkout проверьте окончания строк. Не обновляйте эталонные хеши для обхода проверки. Для новой генерации помимо инфраструктуры нужен комплект сохранённых проб `runs/helsinki-openrouter/flash-probe-2f4be237b12c`. Он включён в полную резервную копию. Доступность модели и её тарифы могут измениться. Исторический replay не требует нового допуска к провайдеру.
