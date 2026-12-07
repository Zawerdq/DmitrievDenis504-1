# Запуск новой версии

В этой папке подключены PythonRobotics Pure Pursuit, scikit-image и SciPy.
Установка, настройки, источники и результаты приведены в [OPEN_SOURCE.md](OPEN_SOURCE.md).

Из папки Susanin_AI выполните

    sudo apt install python3-opencv python3-numpy python3-scipy python3-skimage python3-websocket
    python3 scripts/follow_tape.py --tape red --drive --show --seconds 25

Зелёная линия в окне показывает рассчитанный путь, жёлтая точка — цель.
Состояние и фактические команды x,y обновляются в терминале.
Q в окне и Ctrl+C завершают запуск с отправкой стопа.
Параметры камеры и скорости вынесены в pursuit_settings.json.
Их значения по умолчанию взяты из модели и требуют проверки на роботе.
