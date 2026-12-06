# Gateway transport and hybrid TLS

The built-in transports in the standalone gateway examples require TLS 1.3 and
verify both the certificate chain and the hostname. They do not follow HTTP
redirects. JavaScript uses Node's `node:https` with explicit TLS options.
Python uses a default client SSL context with a TLS 1.3 floor. PHP uses the
TLS 1.3 cURL option or the TLS 1.3 PHP stream method. If the runtime cannot
establish TLS 1.3, the request fails.

`X25519MLKEM768` combines X25519 with ML-KEM-768 for hybrid key exchange. It can
be negotiated when the client's TLS backend, its group configuration, and the
gateway endpoint support the same group. OpenSSL 3.5 includes it in its default
groups. Check the OpenSSL linked by Node and Python, and the TLS backend used
by PHP cURL or streams. Other builds and server policies can negotiate a
different TLS 1.3 group. A classical certificate can still authenticate a
hybrid TLS handshake. [OpenSSL TLS group configuration](https://docs.openssl.org/3.5/man3/SSL_CONF_cmd/)

To check server support with OpenSSL 3.5 or later, require the hybrid group in
a certificate-verified handshake:

```sh
openssl s_client -connect "${GATEWAY_HOST}:443" -servername "$GATEWAY_HOST" \
  -verify_hostname "$GATEWAY_HOST" -verify_return_error -tls1_3 -groups X25519MLKEM768 </dev/null
```

Injected transports use the caller's TLS configuration. Apply the same TLS
floor, certificate checks and redirect policy when replacing a built-in transport.

The release bundle's CycloneDX 1.6 `cbom.json` inventories algorithms selected
in source and the TLS 1.3 transport policy. The installed TLS backend and
remote gateway determine the actual handshake primitives and negotiation.
