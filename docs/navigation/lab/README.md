# Повторение стенда

Текущий контейнер: nodus-pbx-lab (сохранён, остановлен). В текущей машине запуск: `/workspace/nodus-lab/docker start nodus-pbx-lab`, затем `/workspace/nodus-lab/exec pg_ctlcluster 17 main start`. После тестов останавливать PostgreSQL и контейнер. В новом окружении наличие Docker-образов/контейнера не гарантируется — использовать подготовку ниже.

Файлы в этом каталоге: Dockerfile (Debian 13 + системные зависимости), bootstrap.sh (оригинальный архив, Python/БД/wheels), environment.txt (версии текущего прогона), официальная SHA-256 Asterisk. Рабочие скрипты и журналы текущей машины лежат в /workspace/nodus-lab. Не переносить случайно сгенерированные ключи из тестового стенда на рабочую АТС.

Для нового стенда:

1. Прочитать навык cloud-environment-runtime, политику сети и Docker-рекомендации текущей среды. Использовать штатные proxy/CA, не отключать проверку TLS. Сохранить Docker credentials без изменений.
2. Скопировать предоставленный оригинальный архив в /workspace/nodus-lab/original-project.tar.gz. Распаковывать с сохранением прав: tar -xzpf, --strip-components=1. Файлы из текущего workspace могут иметь суженные права; не принимать это за права исходного архива.
3. Собрать Dockerfile с BuildKit-secret proxy_ca, указывающим на текущий доверенный CA bundle. Смонтировать /workspace/nodus-lab в /lab/work, bundle read-only в /run/proxy-ca.pem. Контейнер: root, отдельный PID namespace (по умолчанию), --cap-add SYS_PTRACE, --cpus=4, --memory=8g. Не публиковать порты; не использовать host PID/network и privileged.
4. Для networked exec передать SSL_CERT_FILE, CURL_CA_BUNDLE, PIP_CERT=/run/proxy-ca.pem. Запустить bootstrap.sh. Тестовые nodus_test/nodus_test используются только в изолированной БД.
5. Скачать asterisk-22.5.2.tar.gz и .sha256 из https://github.com/asterisk/asterisk/releases/download/22.5.2/; sha256sum -c должен пройти. Затем ASTERISK_TARBALL=/lab/work/asterisk-22.5.2.tar.gz bash /lab/project/deploy/build-asterisk.sh --jobs 3. В этом контейнере финальный daemon-reload не работает; убедиться, что make install завершился, asterisk -V даёт 22.5.2, обязательные модули на месте.
6. Из /lab/project/server запускать наборы последовательно с NODUS_TEST_ADMIN_URL=postgresql+psycopg://nodus_test:nodus_test@127.0.0.1/postgres и NODUS_ACL_FILE=/tmp/nodus-test-acl.conf:

```sh
/lab/venv/bin/python -m pytest -q --ignore=tests/test_live_asterisk.py --ignore=tests/test_live_ha.py
```

Перед первым живым Asterisk-тестом создать роли через nodus.dbsetup.provision на отдельной nodus_live_bootstrap (пароли не печатать). Затем:

```sh
NODUS_LIVE=1 /lab/venv/bin/python -m pytest -q tests/test_live_asterisk.py
```

Для HA на PG17 скопировать server/tests/test_live_ha.py в server/tests/test_live_ha_pg17.py и заменить только три литерала "16" на "17". Никаких утверждений не менять; явно фиксировать адаптацию. Запустить отдельно с NODUS_LIVE=1. Не собирать одновременно исходный и адаптированный файл в общий набор. На PostgreSQL 16 выполнять оригинал.

Из корня проекта:

```sh
NODUS_NO_APT=1 bash tests_e2e/test_deploy.sh
```

Сценарий намеренно портит код/БД только в своей временной установке и проверяет откаты. Для удаления копии стенда не требуется удалять исходный checkout.

Ожидаемый результат текущего baseline: 949 + 10 + 2 passed, deploy exit 0. Изменение зависимостей или исходников требует нового протокола проверки. Старые XML/логи не принимать за новый запуск; использовать отдельную папку результатов для каждого прогона.
