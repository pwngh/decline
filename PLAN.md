# First release

Everything planned for the first release has shipped except the release itself. This file lists what is still open. The [per-field inventory](docs/coverage.md) describes what is covered.

## Cut the release

No version has been tagged or published. The repository has no tags and no GitHub Release. The package names `@pwngh/decline` on npm, `decline` on PyPI and `pwngh/decline` on Packagist are unregistered.

1. **Choose the version.** The client packages and the catalog share one number. Catalog 0.73.0 is current.
2. **Build and attest.** Run `python3 -B scripts/build_release.py OUTPUT` on a clean checkout of the release commit. Sign the attestation with the SLH-DSA and ML-DSA keys and verify it with `scripts/verify_attestation.py`. See [release attestation](docs/release-attestation.md). The build machine needs Composer on its path and OpenSSL 3.5 or later; add `--types` only where the four type checkers are installed, as the [check workflow](.github/workflows/check.yml) does. That workflow rehearses this step on every change: it builds the bundle, signs it with keys made for the run and verifies it.
3. **Tag and publish.** Tag the commit. Attach the four archives, the manifest and the attestation to a GitHub Release. Publish the npm, PyPI and Composer packages from those archives.
4. **Distribute the public keys** through a channel independent of the repository.

## Open coverage

- **Later Visa editions and other networks.** The profile is read from the 24 October 2026 edition, and Visa replaces the file with each edition. Each edition needs a review and its own profile. Mastercard and other network tokens stay unmapped until a public source of the same quality is reviewed.
- **Authorize.net payment transactions in the sandbox.** The [sandbox checks](scripts/check_authorizenet_sandbox.py) can authorize an approved and a declined test payment with `--payments`, and neither has run with a real merchant. Add a sandbox merchant’s `AUTHORIZENET_API_LOGIN_ID` and `AUTHORIZENET_TRANSACTION_KEY` as repository secrets, then enable `replay_sandbox_payments` on a manual run of the [lifecycle workflow](.github/workflows/catalog-lifecycle.yml). A held transaction has no published trigger. It needs a fraud filter set in that merchant’s sandbox account.

## Open source reviews

The [weekly source audit](https://github.com/pwngh/decline/actions/workflows/source-audit.yml) reproduces every provider profile from its publisher’s current pages. One finding from 14 December 2026 is unresolved.

- **Elavon.** `developer-uat.elavon.com` answers 503 and the production portal shows a maintenance page. The checker falls back to Internet Archive captures of the same two pages, whose documentation matches the reviewed digests, and says so in its result. The catalog still cites the UAT addresses. If the host stays down, cite the archived captures instead.
