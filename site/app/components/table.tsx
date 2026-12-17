import { Inline } from "./inline.tsx";

interface TableProps {
  label: string;
  columns: string[];
  /** Each row starts with its name, shown as code. `Backticks` mark code in the other cells. */
  rows: string[][];
  /** Turns each name into a button that opens the preview `<preview>-<name>`. */
  preview?: string;
}

export function Table({ label, columns, rows, preview }: TableProps) {
  return (
    <div className="table-scroll" role="region" aria-label={label}>
      <table role="table">
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column} scope="col">
                {column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map(([name, ...cells]) => (
            <tr key={name}>
              <th scope="row">
                <code>
                  {preview ? (
                    <button type="button" className="explained" popoverTarget={`fields-${preview}-${name}`}>
                      {name}
                    </button>
                  ) : (
                    name
                  )}
                </code>
              </th>
              {cells.map((cell, i) => (
                <td key={i} data-label={columns[i + 1]}>
                  <Inline text={cell} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
