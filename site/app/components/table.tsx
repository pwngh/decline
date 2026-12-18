import type { HTMLAttributes, ReactNode } from "react";
import { Inline } from "./inline.tsx";

type RowProps = HTMLAttributes<HTMLTableRowElement> & Record<`data-${string}`, string>;

interface TableProps {
  label: string;
  columns: string[];
  /** Each row starts with its name, shown as code. `Backticks` mark code in the other cells. */
  rows: string[][];
  /** Turns each name into a button that opens the preview `<preview>-<name>`. */
  preview?: string;
  /** Attributes for the row of each name, such as a tab stop. */
  rowProps?: (name: string) => RowProps;
}

export function Table({ label, columns, rows, preview, rowProps }: TableProps) {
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
            <tr key={name} {...rowProps?.(name!)}>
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

interface RichTableProps {
  label: string;
  columns: string[];
  /** Each row starts with its name. Cells can hold links and code. */
  rows: ReactNode[][];
}

/** A table of written cells, laid out like Table. */
export function RichTable({ label, columns, rows }: RichTableProps) {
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
          {rows.map(([name, ...cells], row) => (
            <tr key={row}>
              <th scope="row">{name}</th>
              {cells.map((cell, i) => (
                <td key={i} data-label={columns[i + 1]}>
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
