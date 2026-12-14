# First release

Everything planned for the first release has shipped except the release itself. This file lists what is still open. The [per-field inventory](docs/coverage.md) describes what is covered.

## Cut the release

No version has been tagged or published. The repository has no tags and no GitHub Release. The package names `@pwngh/decline` on npm, `decline` on PyPI and `pwngh/decline` on Packagist are unregistered.

1. **Choose the version.** The client packages and the catalog share one number. Catalog 0.72.0 is current.
2. **Build and attest.** Run `python3 -B scripts/build_release.py OUTPUT` on a clean checkout of the release commit. Sign the attestation with the SLH-DSA and ML-DSA keys and verify it with `scripts/verify_attestation.py`. See [release attestation](docs/release-attestation.md).
3. **Tag and publish.** Tag the commit. Attach the four archives, the manifest and the attestation to a GitHub Release. Publish the npm, PyPI and Composer packages from those archives.
4. **Distribute the public keys** through a channel independent of the repository.

## Open coverage

- **Later Visa editions and other networks.** The profile is read from the 24 October 2026 edition, and Visa replaces the file with each edition. Each edition needs a review and its own profile. Mastercard and other network tokens stay unmapped until a public source of the same quality is reviewed.
- **Authorize.net payment transactions in the sandbox.** The [sandbox checks](scripts/check_authorizenet_sandbox.py) replay four fixtures that need no account. Replaying an approval, a decline and a held transaction needs a sandbox merchant’s API login and transaction key, supplied to the workflow as secrets.
- **Braintree ACH returns outside Braintree’s list.** `achReturnCode` maps the seven returns Braintree documents and `RJCT`. Any other Nacha code returns unknown there. Decide whether inspection should add a second result from `nacha / ach / returnCode`, as the Dwolla example does.

## Open source reviews

The [weekly source audit](https://github.com/pwngh/decline/actions/workflows/source-audit.yml) reproduces every provider profile from its publisher’s current pages. One finding from 14 December 2026 is unresolved.

- **Elavon.** `developer-uat.elavon.com` answers 503 and the production portal shows a maintenance page. The checker falls back to Internet Archive captures of the same two pages, whose documentation matches the reviewed digests, and says so in its result. The catalog still cites the UAT addresses. If the host stays down, cite the archived captures instead.
