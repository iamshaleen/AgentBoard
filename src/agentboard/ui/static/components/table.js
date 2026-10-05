// @ts-check
import { h } from '../dom.js';

const CHUNK = 100;

/**
 * Real table in a scroll region. Rows are appended in chunks of 100 via a fragment.
 * @param {{caption:string, columns:Array<{label:string, numeric?:boolean, className?:string, title?:string}>, region:string,
 *          rowHeader?:number, tableClass?:string}} p
 * `tableClass` adds a modifier class to both the scroll region and the table (`table-scroll--x`,
 * `data--x`), so a wide table can opt in to container-query column priority in the stylesheet.
 */
export function table({ caption, columns, region, rowHeader = -1, tableClass = '' }) {
  const tbody = h('tbody');
  const thead = h('thead', {}, h('tr', {}, columns.map((c) => h('th', { scope: 'col', class: (c.numeric ? 'num ' : '') + (c.className ?? ''), title: c.title }, c.label))));
  const tbl = h('table', { class: 'data' + (tableClass ? ' data--' + tableClass : '') }, h('caption', {}, caption), thead, tbody);
  const root = h('div', { class: 'table-scroll' + (tableClass ? ' table-scroll--' + tableClass : ''), role: 'region', 'aria-label': region, tabindex: 0 }, tbl);
  /** @param {any[][]} rows each row = array of cell contents */
  function addRows(rows) {
    for (let i = 0; i < rows.length; i += CHUNK) {
      const frag = globalThis.document.createDocumentFragment();
      for (const cells of rows.slice(i, i + CHUNK)) frag.appendChild(makeRow(cells));
      tbody.appendChild(frag);
    }
  }
  /** @param {any[]} cells */
  function makeRow(cells) {
    return h('tr', {}, cells.map((c, idx) => {
      const col = columns[idx] ?? {};
      const cls = (col.numeric ? 'num ' : '') + (col.className ?? '');
      return idx === rowHeader ? h('th', { scope: 'row', class: cls }, c) : h('td', { class: cls }, c);
    }));
  }
  return { root, tbody, addRows, makeRow, columnCount: columns.length };
}
