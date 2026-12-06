import catalog from '../../data/catalog.json' with {type: 'json'};
import bindings from '../operations.json' with {type: 'json'};
import {customerTextFor} from './customer-text.mjs';
import {decideIn} from './decision.mjs';
import {detectOperationAndInspect, inspectBatchResponse, inspectResponse} from './inspection.mjs';
import {lookupIn} from './lookup.mjs';
import {responseHelpers} from './responses.mjs';

export function processors() {
  return structuredClone(catalog.processors);
}

export function lookup(input) {
  return lookupIn(catalog, input);
}

export function decide(input) {
  return decideIn(catalog, input, inspect);
}

export function inspect(input) {
  return inspectResponse(bindings, lookup, input);
}

export function inspectBatch(items) {
  return inspectBatchResponse(bindings, lookup, items);
}

export function detectAndInspect(input) {
  return detectOperationAndInspect(bindings, inspect, input);
}

export function customerText(input) {
  return customerTextFor(inspect, input);
}

export const decline = {...responseHelpers(lookup, bindings), inspect, inspectBatch, detectAndInspect, customerText, decide};
