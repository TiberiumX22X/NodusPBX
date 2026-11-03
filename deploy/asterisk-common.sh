# Общие данные сборки Asterisk: подключается из build-asterisk.sh (установка поверх /usr) и
# ast-build.sh (версии рядом из портала). Менять список пакетов и модулей нужно только здесь.
AST_BUILD_PKGS=(build-essential pkg-config curl ca-certificates patch bzip2 xz-utils
  libssl-dev libxml2-dev libncurses-dev libsqlite3-dev uuid-dev libedit-dev libxslt1-dev
  libsrtp2-dev libcurl4-openssl-dev unixodbc unixodbc-dev odbc-postgresql gnupg)
AST_MENU_ENABLE=(res_odbc res_config_odbc app_confbridge app_queue res_pjsip res_srtp)
AST_REQUIRED_MODULES=(res_pjsip res_odbc res_config_odbc res_agi res_ari app_queue app_confbridge res_srtp)
AST_CONFIGURE_OPTS=(--with-jansson-bundled --with-pjproject-bundled --without-x11)
