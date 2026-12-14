import bindings from '../operations.json' with {type: 'json'};

const operations = Object.entries(bindings)
    .filter(([name]) => name !== 'authorizeNet.status')
    .map(([name, {processor, format, defaultOperation}]) =>
        ({processor, format, defaultOperation, operation: name.split('.')[1]}));
const byProcessor = Object.groupBy(operations, ({processor}) => processor);

function responseSchema(format) {
  if (format === 'nacha') {
    return {
      description: 'A decoded returnCode object or a 94-character type-99 addenda record with optional LF or CRLF.',
      oneOf: [
        {type: 'object', required: ['returnCode'], properties: {
          returnCode: {type: 'string', pattern: '^R[0-9]{2}$', maxLength: 3, examples: ['R01']},
        }},
        {type: 'string', pattern: '^799R[0-9]{2}[ -~]{88}', anyOf: [
          {maxLength: 94},
          {maxLength: 95, pattern: '\n$'},
          {maxLength: 96, pattern: '\r\n$'},
        ]},
      ],
    };
  }
  if (format === 'elavon') return {type: 'string', description: 'Original Converge XML response.'};
  return {type: ['string', 'object'], description: "Gateway body in this operation's wire format."};
}

export function inspectInputSchema() {
  const oneOf = operations.map(({processor, format, defaultOperation, operation}) => {
    return {
      type: 'object',
      required: byProcessor[processor].length === 1 || defaultOperation ?
          ['processor', 'response'] : ['processor', 'operation', 'response'],
      properties: {processor: {const: processor}, operation: {const: operation}, response: responseSchema(format)},
      additionalProperties: false,
    };
  });
  return {type: 'object', oneOf};
}

// Model tool registration reads named properties from the schema root.
export function inspectToolSchema() {
  const choices = Object.entries(byProcessor)
      .filter(([, rows]) => rows.length > 1)
      // A default operation is the one read when the input names none.
      .map(([processor, rows]) => processor + ' (' +
          rows.filter(row => !row.defaultOperation).map(row => row.operation).join(', ') + ')');
  return {
    type: 'object', required: ['processor', 'response'], additionalProperties: false,
    properties: {
      processor: {type: 'string', enum: Object.keys(byProcessor)},
      operation: {
        type: 'string', enum: [...new Set(operations.map(row => row.operation))],
        description: 'Required for ' + choices.join(', ') + '. Omit for a processor with one operation.',
      },
      response: {
        type: ['object', 'string'],
        description: 'Parsed gateway response or its original wire text. Elavon requires original Converge XML text. ' +
          'For Nacha, supply an object such as {"returnCode":"R01"} or a 94-character type-99 addenda record.',
      },
    },
  };
}
