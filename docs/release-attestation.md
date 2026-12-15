# Release attestation

`python3 scripts/build_release.py OUTPUT` exports the four tested archives,
`manifest.json`, `cbom.json`, the catalog, the merchant test vectors, the license,
and the third-party notices. `RELEASE_ATTESTATION.json` records SHA-384 and
SHA3-512 for all ten files.

Supply `--slh-key SLH_PRIVATE.pem --ml-key ML_PRIVATE.pem` to sign the exact
attestation bytes with SLH-DSA-SHA2-128s (FIPS 205) and ML-DSA-65 (FIPS 204).
Use OpenSSL 3.5 or later with both algorithms enabled. Keep private keys
outside the bundle.

A signed build also creates `decline-<version>-verification.zip`. Attach it to the release
alongside the standalone packages. It contains the ten files, the attestation,
and both detached signatures. The catalog and test vectors stay under `data/`.

A release signing service can also consume the exact attestation file as input
and write the two detached OpenSSL-compatible signatures named in the
attestation. Distribute the public keys through an independent trust channel.
An unsigned build is suitable for local package testing only. An OIDC or
Sigstore envelope alone does not satisfy this verification policy.

To check a download, extract the ZIP into a new directory. Run the verifier
from a trusted checkout with the two independently pinned public keys.

```sh
unzip decline-0.73.0-verification.zip -d download
python3 scripts/verify_attestation.py download --slh-key TRUSTED_SLH.pem --ml-key TRUSTED_ML.pem
```

Verification requires both pinned public keys, both signatures, and both
digests for every covered file. Install the verified archives from `download/`.
For a local build, pass `OUTPUT` in place of `download`.
