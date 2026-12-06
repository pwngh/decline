# Release attestation

`python3 scripts/build_release.py OUTPUT` exports the four tested archives,
their existing manifest, and the inputs covered by `RELEASE_ATTESTATION.json`.
The attestation records SHA-384 and SHA3-512 for every covered file.

Supply `--slh-key SLH_PRIVATE.pem --ml-key ML_PRIVATE.pem` to sign the exact
attestation bytes with SLH-DSA-SHA2-128s (FIPS 205) and ML-DSA-65 (FIPS 204).
Use OpenSSL 3.5 or later with both algorithms enabled. Keep private keys
outside the bundle.

A release signing service can also consume the exact attestation file as input
and write the two detached OpenSSL-compatible signatures named in the
attestation. Distribute the public keys through an independent trust channel.
An unsigned build is suitable for local package testing only. An OIDC or
Sigstore envelope alone does not satisfy this verification policy.

```sh
python3 scripts/verify_attestation.py OUTPUT --slh-key TRUSTED_SLH.pem --ml-key TRUSTED_ML.pem
```

Verification requires both pinned public keys, both signatures, and both
digests for every covered file.
