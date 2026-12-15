# After the first release

[Decline 0.73.0](https://github.com/pwngh/decline/releases/tag/v0.73.0) shipped on 15 December 2026. The clients bundle the same catalog. See the [per-field inventory](docs/coverage.md) for coverage.

| Client | Published package |
| --- | --- |
| JavaScript | [@pwngh/decline on npm](https://www.npmjs.com/package/@pwngh/decline) |
| Python | [decline on PyPI](https://pypi.org/project/decline/) |
| PHP | [pwngh/decline on Packagist](https://packagist.org/packages/pwngh/decline) |

## Release verification

The release includes the four package archives and `decline-0.73.0-verification.zip`. Follow the [verification guide](docs/release-attestation.md) to check the signed downloads. Distribute the public keys through a channel independent of the repository so users can establish trust.

## Open coverage

- **Later Visa editions and other networks.** The profile is read from the 24 October 2026 edition, and Visa replaces the file with each edition. Each edition needs a review and its own profile. Mastercard and other network tokens stay unmapped until a public source of the same quality is reviewed.
- **Authorize.net payment transactions in the sandbox.** The [sandbox checks](scripts/check_authorizenet_sandbox.py) can authorize an approved and a declined test payment with `--payments`, and neither has run with a real merchant. Add a sandbox merchant’s `AUTHORIZENET_API_LOGIN_ID` and `AUTHORIZENET_TRANSACTION_KEY` as repository secrets, then enable `replay_sandbox_payments` on a manual run of the [lifecycle workflow](.github/workflows/catalog-lifecycle.yml). A held transaction has no published trigger. It needs a fraud filter set in that merchant’s sandbox account.

## Open source reviews

The [weekly source audit](https://github.com/pwngh/decline/actions/workflows/source-audit.yml) checks provider data against live pages and pinned references. A [separate audit](https://github.com/pwngh/decline/actions/workflows/citation-audit.yml) checks quotes and links on supported pages. One finding from 14 December 2026 is unresolved.

- **Elavon.** `developer-uat.elavon.com` answers 503 and the production portal shows a maintenance page. The checker falls back to Internet Archive captures of the same two pages, whose documentation matches the reviewed digests, and says so in its result. The catalog still cites the UAT addresses. If the host stays down, cite the archived captures instead.
