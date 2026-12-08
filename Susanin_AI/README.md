# Сусанин ИИ: гусеничный робот с автопилотом по красной ленте

Учебный проект команды курса BOTS 2026 (МФТИ). Аппаратная основа: Raspberry Pi 4, USB-камера и контроллер ESP32 с драйвером TB6612FNG на базе [набора BOTS](https://github.com/m112521/bots/tree/esp32-tb6612).

## Полевой заезд

7 декабря 2026 года робот успешно прошёл испытательную трассу по красной ленте в автономном режиме. Автономный подъём на горку не подтверждён.

В заезде использовался отдельный контроллер без ROS 2. Raspberry Pi 4 выделяет красную ленту на кадрах USB-камеры, строит путь и отправляет команды на ESP32 напрямую по WebSocket. Для слежения за путём команда использовала функцию Pure Pursuit из PythonRobotics и адаптировала её к гусеничному приводу.

- [Версия, с которой прошли трассу](https://github.com/Zawerdq/DmitrievDenis504-1/tree/ee21b2a541eb2d2bab6ec48ed70e8b084a90546b/Susanin_AI)
- [Запуск на Raspberry Pi 4 и описание заимствованных компонентов](OPEN_SOURCE.md)

## Ранний прототип на ROS 2

До полевого заезда был разработан прототип с узлами ROS 2 и веб-страницей оператора. Документация ниже относится к этому прототипу.

**Обзор с иллюстрациями:** [docs/Susanin_AI_overview.pdf](docs/Susanin_AI_overview.pdf).

### Состояние

* Управление через ROS 2 по Wi-Fi **проверено на стенде** (робот без гусеничных ремней):
  связь, вперёд, поворот, блокировка при останове.
* Автопилот, режимы и страничка оператора написаны и проверены **в симуляторе и на
  эмуляторе прошивки**. Полевой заезд выше относится к отдельному контроллеру, а не к этой версии.
* Узлы работают с прошивкой ESP32, которая стоит на роботе, без её изменения. Вариант
  прошивки с быстрым остановом при потере связи подготовлен, но не скомпилирован под ESP32
  и не прошит.

Подробно: [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md), [docs/FIELD_TESTS.md](docs/FIELD_TESTS.md).

### Как это было устроено

```
камера ─▶ susanin_autopilot ─▶ /cmd_vel ─▶ susanin_control ─▶ susanin_esp32_bridge ─▶ Wi-Fi ─▶ ESP32 ─▶ моторы
          зрение, шаги трассы              ограничения,        протокол прошивки,
                                           рампа, останов      контроль связи
телефон ─▶ страничка оператора (режим MANUAL/AUTO, СТОП)   телефон ─▶ веб-джойстик ESP32 (в режиме MANUAL)
```

| Путь | Что там |
|---|---|
| [docs/Susanin_AI_overview.pdf](docs/Susanin_AI_overview.pdf) | наглядный обзор на 4 страницы (исходник — `docs/overview/`, сборка — `scripts/build_overview_pdf.ps1`) |
| [docs/AUTOPILOT.md](docs/AUTOPILOT.md) | автопилот: как работает, порядок заезда, настройка по записи |
| [docs/DEPLOY_PI.md](docs/DEPLOY_PI.md) | развёртывание на Raspberry Pi (Docker, автозапуск) |
| [docs/SETUP.md](docs/SETUP.md) | установка без Docker, сеть, калибровка движения |
| [docs/INTERFACES.md](docs/INTERFACES.md) | узлы, топики, страничка оператора |
| [docs/FIELD_TESTS.md](docs/FIELD_TESTS.md) | испытания: что проверено на эмуляторе, стенде, трассе |
| [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md) | известные проблемы и что блокирует демонстрацию |
| [docs/AUDIT.md](docs/AUDIT.md) | исходный аудит: прошивка, схема, электрика |
| [ros2_ws/src/susanin_autopilot](ros2_ws/src/susanin_autopilot) | зрение, автопилот, режимы, симулятор |
| [ros2_ws/src/susanin_control](ros2_ws/src/susanin_control) | узел управления |
| [ros2_ws/src/susanin_esp32_bridge](ros2_ws/src/susanin_esp32_bridge) | мост к ESP32 и эмулятор прошивки |
| [ros2_ws/src/susanin_bringup](ros2_ws/src/susanin_bringup) | launch и единственный YAML с параметрами |
| [scripts/](scripts) | запись с камеры, прогон записей, диагностика, сквозная проверка |
| [firmware/](firmware/README.md) | прошивка BOTS (на роботе) и вариант с правками (не прошит) |
| [docker/](docker) | образ и compose для Pi |

### Запуск раннего прототипа

На Raspberry Pi (подробно — [docs/DEPLOY_PI.md](docs/DEPLOY_PI.md)):

```bash
docker compose -f docker/compose.yaml up -d --build
```

Страничка оператора: `http://192.168.4.10:8080`, веб-джойстик: `http://192.168.4.1`.

Запись с камеры и проверка алгоритма по ней (ноутбук или Pi, без ROS):

```bash
python scripts/record_camera.py --seconds 60 --name after_hill
python scripts/vision_replay.py recordings/after_hill
```

Проверка всего ПО без робота:

```bash
bash scripts/ros_smoke_test.sh              # в окружении ROS 2
python scripts/vision_replay.py --demo      # автопилот на условной трассе
```

Первые включения моторов — только на подставке: [docs/FIELD_TESTS.md](docs/FIELD_TESTS.md).

## Команда

Дмитриев Денис, Кайтуров Никита, Шеломанов Данила.

Вклад Дениса Дмитриева: электроника, работа с прошивкой ESP32, интеграция управления Raspberry Pi 4 с гусеничным шасси и испытания на реальном роботе.

Telegram: https://t.me/susanin67ai
