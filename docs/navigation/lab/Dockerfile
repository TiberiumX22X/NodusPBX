FROM debian:trixie
ENV DEBIAN_FRONTEND=noninteractive
RUN --mount=type=secret,id=proxy_ca,required=true \
    export SSL_CERT_FILE=/run/secrets/proxy_ca CURL_CA_BUNDLE=/run/secrets/proxy_ca; \
    apt-get -o Acquire::https::CaInfo=/run/secrets/proxy_ca update && \
    apt-get -o Acquire::https::CaInfo=/run/secrets/proxy_ca install -y --no-install-recommends \
      python3 python3-venv python3-pip postgresql-17 postgresql-client-17 \
      build-essential pkg-config curl ca-certificates patch bzip2 xz-utils \
      libssl-dev libxml2-dev libncurses-dev libsqlite3-dev uuid-dev libedit-dev libxslt1-dev \
      libsrtp2-dev libcurl4-openssl-dev unixodbc unixodbc-dev odbc-postgresql gnupg \
      rsync ffmpeg nftables keepalived iproute2 iputils-ping psmisc procps systemd \
      libcap2-bin && rm -rf /var/lib/apt/lists/*
WORKDIR /lab/project
CMD ["sleep", "infinity"]
