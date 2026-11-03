
[transport-tls]
type=transport
protocol=tls
bind=@SIP_BIND@:@TLS_PORT@
@NET@
@TOS@
cert_file=@TLS_CERT@
priv_key_file=@TLS_KEY@
method=tlsv1_2
