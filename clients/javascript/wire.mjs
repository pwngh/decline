const porticoNamespace = 'http://Hps.Exchange.PosGateway';
const soapNamespaces = new Set([
  'http://schemas.xmlsoap.org/soap/envelope/',
  'http://www.w3.org/2003/05/soap-envelope',
]);
const convergeFields = [
  'ssl_result', 'ssl_result_message', 'ssl_issuer_response', 'errorCode',
];

function record(value) {
  if (value !== null && typeof value === 'object' && !Array.isArray(value)) {
    return value;
  }
}

// Preserve the input mode even when an own accessor makes the request unreadable.
export const unreadable = Symbol('unreadable property');

export function readRequest(input) {
  try {
    if (!record(input)) return null;
    const descriptors = Object.getOwnPropertyDescriptors(input);
    const values = Object.create(null);
    for (const key of Reflect.ownKeys(descriptors)) {
      const descriptor = descriptors[key];
      values[key] = Object.hasOwn(descriptor, 'value') ? descriptor.value : unreadable;
    }
    return values;
  } catch {
    return null;
  }
}

function property(value, key) {
  if (record(value) && Object.hasOwn(value, key)) {
    return value[key];
  }
}

function json(input) {
  if (typeof input !== 'string') {
    return record(input);
  }
  return record(JSON.parse(input.replace(/^\uFEFF/u, '')));
}

function form(input) {
  if (typeof input !== 'string' && !(input instanceof URLSearchParams)) {
    return record(input);
  }
  const values = Object.create(null);
  const parameters =
      typeof input === 'string' ? new URLSearchParams(input) : input;
  for (const [key, value] of parameters) {
    if (!Object.hasOwn(values, key)) {
      values[key] = value;
    } else if (Array.isArray(values[key])) {
      values[key].push(value);
    } else {
      values[key] = [values[key], value];
    }
  }
  return values;
}

function domNode(element) {
  return {
    local: element.localName,
    uri: element.namespaceURI ?? '',
    get children() {
      return Array.from(element.children, domNode);
    },
    get text() {
      return element.textContent;
    },
  };
}

function xml(input) {
  if (typeof globalThis.DOMParser !== 'function') {
    return parseWithSaxes(input);
  }
  if (input.includes('<!DOCTYPE')) {
    return;
  }
  const document = new DOMParser().parseFromString(input, 'application/xml');
  if (document.getElementsByTagNameNS('*', 'parsererror').length) {
    return;
  }
  return domNode(document.documentElement);
}

function parseWithSaxes(input) {
  const {createRequire} = globalThis.process.getBuiltinModule('node:module');
  const require = createRequire(import.meta.url);
  const {SaxesParser} = require('./vendor/saxes/saxes.cjs');
  const parser = new SaxesParser({xmlns: true});
  let root;
  const stack = [];
  parser.on('doctype', () => {
    throw new Error('Invalid response XML');
  });
  parser.on('opentag', ({local, uri}) => {
    const node = {local, uri, children: [], text: ''};
    const parent = stack.at(-1);
    if (parent) {
      parent.children.push(node);
    } else {
      root = node;
    }
    stack.push(node);
  });
  function collectText(text) {
    const node = stack.at(-1);
    if (node) {
      node.text += text;
    }
  }
  parser.on('text', collectText);
  parser.on('cdata', collectText);
  parser.on('closetag', () => stack.pop());
  parser.write(input).close();
  return root;
}

function child(node, local, uri = '') {
  if (!node) {
    return;
  }
  const matches = node.children.filter(
      (entry) => entry.local === local && entry.uri === uri);
  if (matches.length > 1) {
    throw new Error('Ambiguous response XML');
  }
  return matches[0];
}

function text(node) {
  if (node?.children.length === 0) {
    return node.text;
  }
}

function porticoInt(value) {
  if (typeof value === 'string') {
    const lexical = value.replace(/^[ \t\r\n]+|[ \t\r\n]+$/gu, '');
    if (!/^[+-]?[0-9]+$/u.test(lexical)) {
      return;
    }
    value = Number(lexical);
  }
  if (Number.isInteger(value) && value >= -2147483648 && value <= 2147483647) {
    return String(value);
  }
}

function porticoFields(gateway, status) {
  const code = porticoInt(gateway);
  const response = {};
  if (code !== undefined) {
    response.Header = {GatewayRspCode: code};
  }
  if (typeof status === 'string') {
    response.CheckQuery = {TransactionStatus: status};
  }
  if (Object.keys(response).length) {
    return response;
  }
}

function porticoObject(input) {
  const wrapped = property(input, 'PosResponse') ?? input;
  const body = property(wrapped, 'Ver1.0') ?? wrapped;
  const header = property(body, 'Header');
  const gateway = property(header, 'GatewayRspCode');
  const transaction = property(body, 'Transaction');
  const query = property(transaction, 'CheckQuery') ??
      property(body, 'CheckQuery');
  return porticoFields(gateway, property(query, 'TransactionStatus'));
}

function porticoChild(parent, local) {
  return child(parent, local, porticoNamespace);
}

function heartland(input) {
  if (typeof input !== 'string') {
    return porticoObject(input);
  }
  let root = xml(input);
  if (root?.local === 'Envelope' && soapNamespaces.has(root.uri)) {
    const body = child(root, 'Body', root.uri);
    root = porticoChild(body, 'PosResponse');
  }
  if (root?.local !== 'PosResponse' || root.uri !== porticoNamespace) {
    return;
  }
  const version = porticoChild(root, 'Ver1.0');
  const header = porticoChild(version, 'Header');
  const gateway = text(porticoChild(header, 'GatewayRspCode'));
  const transaction = porticoChild(version, 'Transaction');
  const query = porticoChild(transaction, 'CheckQuery');
  return porticoFields(gateway, text(porticoChild(query, 'TransactionStatus')));
}

function elavon(input) {
  if (typeof input !== 'string') {
    return;
  }
  const root = xml(input);
  if (root?.local !== 'txn' || root.uri !== '') {
    return;
  }
  const response = {};
  for (const field of convergeFields) {
    const value = text(child(root, field));
    if (value !== undefined) {
      response[field] = value;
    }
  }
  if (Object.keys(response).length) {
    return response;
  }
}

function nacha(input) {
  let code;
  if (typeof input === 'string') {
    const line = input.replace(/\r?\n$/u, '');
    if (!/^799[ -~]{91}$/u.test(line)) {
      return;
    }
    code = line.slice(3, 6);
  } else {
    code = property(input, 'returnCode');
  }
  if (typeof code === 'string' && /^R[0-9]{2}$/u.test(code)) {
    return {returnCode: code};
  }
}

function hasResponseMti(response) {
  return typeof response.mti === 'string' &&
      /^0[1-8][1357][0-5]$/u.test(response.mti);
}

function iso(input) {
  const response = json(input);
  if (!response) {
    return;
  }
  if (Object.hasOwn(response, 'mti') && !hasResponseMti(response)) {
    return;
  }
  const fields = property(response, 'fields') ?? response;
  const value = property(fields, '39');
  if (typeof value === 'string') {
    return {'39': value};
  }
}

export function decodeBody(input, format) {
  try {
    switch (format) {
      case 'json':
        return json(input);
      case 'form':
        return form(input);
      case 'heartland':
        return heartland(input);
      case 'elavon':
        return elavon(input);
      case 'nacha':
        return nacha(input);
      case 'iso':
        return iso(input);
      default:
        return undefined;
    }
  } catch {
    return undefined;
  }
}
