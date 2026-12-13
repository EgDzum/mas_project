# DeepSeek V4 Pro через OpenRouter

Отдельная серия для Helsinki smoke 01. Модель `deepseek/deepseek-v4-pro`, reasoning high, провайдер `baidu/fp8`, без переключения провайдера. У GPT-5.4 был medium. Сравнение серий включает различие режимов reasoning. Стратегии и лимиты планирования сохранены.

[Тарифы и возможности](https://openrouter.ai/api/v1/models/deepseek/deepseek-v4-pro/endpoints) проверены 12 декабря 2026 года. На миллион токенов вход стоит $0.20787, кешированный вход $0.01722, выход $0.41574. При 250 000 входных и 40 000 выходных без кеша расчёт составляет $0.0685971. Общий предел запуска остаётся $1.20. При изменении тарифа preflight останавливается. [Ограничение цены в запросе](https://openrouter.ai/docs/guides/routing/provider-selection) защищает от повышения тарифа во время работы.

Для предварительной оценки входа используется o200k_base с запасом. Это приближение для DeepSeek. Денежный резерв учитывает весь сериализованный запрос. Фактический расход берётся из usage. Провайдер объявляет auto и structured_outputs. Принудительный выбор конкретной функции не используется. Реальную совместимость проверяют отдельные пробы.

## PowerShell

Нужны локальная Valhalla и для платных запросов переменная окружения OPENROUTER_API_KEY. Базовая команда бесплатна.

```powershell
$python = ".\.venv\Scripts\python.exe"
$runner = "scripts/run_openrouter_helsinki.py"
$single = "configs/helsinki.openrouter-single-v4-dsv4-40k.toml"
$probe = "helsinki_smoke_01-dsv4-probes-03"
[bool]$env:OPENROUTER_API_KEY
& $python -B $runner --config $single
```

Четыре платные пробы с общим потолком $0.01 проверяют два инструмента за ход, реакцию на ошибку, завершение и строгий JSON. Запускать один раз.

```powershell
& $python -B $runner --config $single --run-id $probe --probes-only --allow-api
```

После появления `passed.json` в папке проб выбрать одну строку таблицы. Для повторного использования нужны неизменные код, данные и тарифы.

| Архитектура | $label | $role |
|---|---|---|
| Single Agent | single-v4 | single_agent |
| Fixed Workflow | pool-v2 | workflow |
| Simple MAS | mas-v2 | mas |
| Blackboard MAS | blackboard-v1 | blackboard |

Пример проверки допуска к полному запуску без генерации. Для платного запуска добавить `--allow-api` в конец последней команды.

```powershell
$label = "single-v4"
$role = "single_agent"
& $python -B $runner --config "configs/helsinki.openrouter-$label-dsv4-40k.toml" --run-id "helsinki_smoke_01-dsv4-$role-02" --reuse-probes-from $probe --cost-usd 1.20
```
