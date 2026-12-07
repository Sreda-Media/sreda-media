# Ресурсный gate наблюдаемости — отчёт

| | |
| --- | --- |
| Дата | 08.12.2026 |
| Замер | `active-gate-v2-20261207T210126Z` (43 samples, файл `complete`) |
| Хост | `club-server` (shared-host: CMS staging, PyBot, Minecraft, WG, v2raya) |
| Стек | Grafana 12.3.0, Loki 3.5.5, Alloy v1.10.1, Prometheus v3.8.1, node_exporter v1.10.2, blackbox_exporter v0.26.0, GlitchTip 7.0.0 |
| Основание | ADR 0006 §4, ADR 0005, [resource-budget.md](resource-budget.md) |

## Методика

Активный сценарий ~43 минуты:

| Фаза | Длительность | Нагрузка |
| --- | --- | --- |
| `idle` | 5 мин | нет |
| `http-2/5/10/15rps` | по 4 мин | GET витрины + `/healthz` CMS через `--resolve` (hairpin) |
| `log-10/30/60` | по 3 мин | JSON-строки по контракту ADR 0005 прямо в Loki push API |
| `dashboards` | 3 мин | запросы к `/api/ds/query` (Prometheus) |
| `cooldown` | 10 мин | нет |

Guard — только по памяти: `MemAvailable < 7.5 GiB` или `SwapFree < 2 GiB`.
Абсолютный `load1` не используется: на shared-host его формируют чужие
контейнеры (в момент ложного срабатывания первого прогона `cadvisor` показывал
2073% CPU, `pybot` workers — по 100%, а весь наш стек — 8%).

## Результаты

| Показатель | Значение | Порог | Вердикт |
| --- | --- | --- | --- |
| RAM observability-стека (idle) | **376 MiB** | ≤512 MiB | PASS |
| RAM observability-стека (peak) | **370–392 MiB** | ≤512 MiB | PASS |
| Маржинальная RAM при включении стека | **~200 MiB** (9.47 → 9.27 GiB `MemAvailable`) | ≤512 MiB | PASS |
| CPU стека (idle / peak) | **3.4% / 3.8%**, max 20.3% одного ядра | ≤10% хоста | PASS |
| `MemAvailable` минимум под нагрузкой | **8.92 GiB** | ≥7.5 GiB | PASS |
| `SwapFree` минимум | **3.13 GiB** | ≥2 GiB | PASS |
| Диск `/` | **+29 MiB** за 43 мин | — | PASS |
| Loki ingestion | **18 000 / 18 000** строк (`component="loadgen"`) | без потерь | PASS |
| OOM / рестарты наших контейнеров | **0 / 0** | 0 | PASS |
| Чужие контейнеры | не затронуты | — | PASS |

## Решения

1. **`--profile logs` (Prometheus, node_exporter, blackbox_exporter) — оставить включённым.** Стоимость стека укладывается в бюджет, OOM и рестартов нет.
2. **`--profile sql` — не включать.** Операционные события пока помещаются в JSON-логи; отдельное решение при появлении табличных запросов.
3. **Alloy — filtered через symlink-фильтр `sreda-*`.** Чужие логи в Loki не попадают (проверено: единственная компонента — `cms-api`, ноль стримов `pybot`/`minecraft`/`v2raya`/`wg-easy`/`cadvisor`). `docker-socket-proxy` оставлен как задел под Docker API, но не используется.
4. **Внешняя доступность** — ежедневный GitHub-чек `backup-heartbeat.yml`; проба `sreda-external` проверяет prod-витрину с того же хоста через `host-gateway` и не заменяет внешний монитор.

## Ограничения

- Замер на shared-host: `load1` и всплески CPU в значительной степени принадлежат соседним проектам, поэтому абсолютные пики хоста не показательны. Критерий — память и отсутствие OOM.
- Два контейнера `sreda-cms-staging-tunnel*` находятся в `Exited (137)` с 4–5 декабря — это предшествующее состояние, к замеру не относится.
- Долгосрочное накопление TSDB/Loki проверяется отдельной неблокирующей контрольной точкой; 43 минуты показывают стоимость работы, а не рост за месяц.
