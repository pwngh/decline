import {createHash, timingSafeEqual} from 'node:crypto';
import {readFileSync} from 'node:fs';

const path = new URL('../../data/catalog.json', import.meta.url);
let snapshot;

function matches(digest, expected) {
  return typeof expected === 'string' && expected.length === digest.length * 2 &&
    /^[0-9a-f]+$/iu.test(expected) &&
    timingSafeEqual(digest, Buffer.from(expected, 'hex'));
}

export function withCatalog(options, operation) {
  let catalog;
  try {
    const sha256 = process.env.DECLINE_CATALOG_SHA256;
    const sha384 = process.env.DECLINE_CATALOG_SHA384;
    const pin = options == null ? undefined : Object.getOwnPropertyDescriptor(options, 'expectedCatalogSha256');
    if (!snapshot) {
      const bytes = readFileSync(path);
      snapshot = {
        bytes,
        catalog: JSON.parse(bytes),
        sha256: createHash('sha256').update(bytes).digest(),
        sha384: createHash('sha384').update(bytes).digest(),
      };
    }
    if ((pin && (!Object.hasOwn(pin, 'value') || !matches(snapshot.sha256, pin.value))) ||
        (sha256 !== undefined && !matches(snapshot.sha256, sha256)) ||
        (sha384 !== undefined && !matches(snapshot.sha384, sha384))) {
      return {error: 'catalog_integrity_failed'};
    }
    catalog = snapshot.catalog;
  } catch {
    return {error: 'catalog_integrity_failed'};
  }
  return operation(catalog, snapshot.bytes);
}
