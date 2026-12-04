# Node XML parser

Node reads raw Heartland and Elavon XML with the parser shipped here. Browsers
use their own `DOMParser`.

| Upstream release | Runtime files | License |
| --- | --- | --- |
| [saxes 6.0.0](https://registry.npmjs.org/saxes/-/saxes-6.0.0.tgz) | `saxes.js` | [ISC and upstream notices](saxes/LICENSE) |
| [xmlchars 2.2.0](https://registry.npmjs.org/xmlchars/-/xmlchars-2.2.0.tgz) | `xml/1.0/ed5.js`, `xml/1.1/ed2.js`, `xmlns/1.0/ed3.js` | [MIT](xmlchars/LICENSE) |

The files use the CommonJS extension `.cjs`. The three `xmlchars` imports in
`saxes.cjs` point to their local copies. All other JavaScript matches the
release archives. The saxes license comes from its [release commit](https://github.com/lddubeau/saxes/blob/211fa0ebec9b628affc09219199639887174bfc3/LICENSE).

Use these SHA-512 values to verify the release archives.

```text
saxes     sha512-xAg7SOnEhrm5zI3puOOKyy1OMcMlIJZYNJY7xLBwSze0UjhPLnWfj2GF2EpT0jmzaJKIWKHLsaSSajf35bcYnA==
xmlchars  sha512-JZnDKK8B0RCDw84FNdDAIpZK+JuJw+s7Lz8nksI7SIuU3UXJJslUthsi+uWBUYOwPFwW7W7PRLRfUKpxjtjFCw==
```
