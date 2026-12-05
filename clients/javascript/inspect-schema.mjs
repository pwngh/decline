import bindings from '../operations.json' with {type: 'json'};

const operations = Object.entries(bindings)
    .filter(([name]) => name !== 'authorizeNet.status')
    .map(([name, {processor, format}]) => ({processor, format, operation: name.split('.')[1]}));
const byProcessor = Object.groupBy(operations, ({processor}) => processor);

export function inspectInputSchema() {
  const oneOf = operations.map(({processor, format, operation}) => {
    const response = format === 'elavon' ?
        {type: 'string', description: 'Original Converge XML response.'} :
        {type: ['string', 'object'], description: "Gateway body in this operation's wire format."};
    return {
      type: 'object',
      required: byProcessor[processor].length === 1 ? ['processor', 'response'] : ['processor', 'operation', 'response'],
      properties: {processor: {const: processor}, operation: {const: operation}, response},
      additionalProperties: false,
    };
  });
  return {type: 'object', oneOf};
}

// Model tool registration reads named properties from the schema root.
export function inspectToolSchema() {
  const choices = Object.entries(byProcessor)
      .filter(([, rows]) => rows.length > 1)
      .map(([processor, rows]) => processor + ' (' + rows.map(row => row.operation).join(', ') + ')');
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
        description: 'Parsed gateway response or its original wire text. Elavon requires original Converge XML text.',
      },
    },
  };
}
