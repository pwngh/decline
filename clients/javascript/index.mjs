import bindings from '../operations.json' with {type: 'json'};
import {withCatalog} from './catalog-integrity.mjs';
import {customerTextFor} from './customer-text.mjs';
import {decideIn} from './decision.mjs';
import {detectOperationAndInspect, inspectBatchResponse, inspectResponse} from './inspection.mjs';
import {lookupIn} from './lookup.mjs';
import {responseHelpers} from './responses.mjs';

function inspector(catalog) {
  return input => inspectResponse(bindings, args => lookupIn(catalog, args), input);
}

export function processors(options) {
  return withCatalog(options, catalog => structuredClone(catalog.processors));
}

export function lookup(input, options) {
  return withCatalog(options, catalog => lookupIn(catalog, input));
}

export function decide(input, options) {
  return withCatalog(options, catalog => decideIn(catalog, input, inspector(catalog)));
}

export function inspect(input, options) {
  return withCatalog(options, catalog => inspector(catalog)(input));
}

export function inspectBatch(items, options) {
  return withCatalog(options, catalog => inspectBatchResponse(bindings, args => lookupIn(catalog, args), items));
}

export function detectAndInspect(input, options) {
  return withCatalog(options, catalog => detectOperationAndInspect(bindings, inspector(catalog), input));
}

export function customerText(input) {
  return customerTextFor(inspect, input);
}

export const decline = {...responseHelpers(lookup, bindings), inspect, inspectBatch, detectAndInspect, customerText, decide};
